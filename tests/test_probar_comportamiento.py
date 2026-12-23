import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.api.deps import get_user_jwt
from app.database import Base, get_db
from app.routers import comportamiento as comportamiento_router
from motor.constantes import CANCHA_ALTO, CANCHA_ANCHO
from motor.estado import Pelota


@pytest.fixture
def entorno_preview(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_local = sessionmaker(bind=engine, autoflush=False)
    db = session_local()
    usuario = models.User(
        username="preview-user",
        email="preview@example.com",
        hashed_password="x",
    )
    db.add(usuario)
    db.flush()
    club = models.Club(name="Preview FC", photo="preview.png", owner_id=usuario.id)
    db.add(club)
    db.flush()
    comportamiento = models.Comportamiento(
        nombre="Ir a la pelota",
        codigo_python="perseguir_pelota()",
        club_id=club.id,
    )
    db.add(comportamiento)
    db.commit()
    usuario_id = usuario.id
    club_id = club.id
    comportamiento_id = comportamiento.id
    db.close()

    app = FastAPI()

    def get_test_db():
        sesion = session_local()
        try:
            yield sesion
        finally:
            sesion.close()

    app.dependency_overrides[get_db] = get_test_db
    app.dependency_overrides[get_user_jwt] = lambda: SimpleNamespace(id=usuario_id)
    app.include_router(comportamiento_router.router)
    client = TestClient(app)
    captured = {}

    def avanzar_tick(partido, scripts, _rng):
        captured["scripts"] = scripts.copy()
        captured.setdefault("partido_inicial", partido)
        jugador = partido.jugadores[1]
        jugadores = partido.jugadores.copy()
        jugadores[1] = replace(jugador, x=jugador.x + 1)
        return replace(
            partido,
            tick=partido.tick + 1,
            jugadores=jugadores,
            pelota=Pelota(
                partido.pelota.x + 0.5,
                partido.pelota.y,
                partido.pelota.vx,
                partido.pelota.vy,
            ),
        )

    monkeypatch.setattr(comportamiento_router, "avanzar_tick", avanzar_tick)
    yield SimpleNamespace(
        client=client,
        session_local=session_local,
        usuario_id=usuario_id,
        club_id=club_id,
        comportamiento_id=comportamiento_id,
        captured=captured,
        app=app,
        restaurar_motor=lambda funcion: monkeypatch.setattr(
            comportamiento_router, "avanzar_tick", funcion
        ),
    )

    app.dependency_overrides.clear()
    db = session_local()
    Base.metadata.drop_all(bind=engine)
    db.close()
    engine.dispose()


def test_preview_devuelve_frames_con_estado_sintetico_y_no_persiste(entorno_preview):
    response = entorno_preview.client.post(
        f"/api/comportamientos/{entorno_preview.comportamiento_id}/probar"
    )

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["ancho_cancha"] == CANCHA_ANCHO
    assert data["alto_cancha"] == CANCHA_ALTO
    assert data["ticks"] == comportamiento_router.TICKS_PREVIEW_COMPORTAMIENTO
    assert len(data["frames"]) == comportamiento_router.TICKS_PREVIEW_COMPORTAMIENTO + 1
    assert data["frames"][0] == {
        "tick": 0,
        "jugador": {"x": CANCHA_ANCHO / 2 - 1.0, "y": CANCHA_ALTO / 2},
        "companero": {"x": CANCHA_ANCHO / 2 + 5.0, "y": CANCHA_ALTO / 2},
        "pelota": {"x": CANCHA_ANCHO / 2, "y": CANCHA_ALTO / 2},
    }
    assert data["frames"][-1]["jugador"]["x"] == CANCHA_ANCHO / 2 + 19.0
    assert all(
        frame["companero"] == {"x": CANCHA_ANCHO / 2 + 5.0, "y": CANCHA_ALTO / 2}
        for frame in data["frames"]
    )
    assert data["frames"][-1]["pelota"]["x"] == 60.0

    partido = entorno_preview.captured["partido_inicial"]
    jugador = partido.jugadores[1]
    companero = partido.jugadores[2]
    assert (jugador.speed, jugador.strength, jugador.power, jugador.agility, jugador.control) == (
        60, 60, 60, 60, 60
    )
    assert (companero.speed, companero.strength, companero.power, companero.agility, companero.control) == (
        60, 60, 60, 60, 60
    )
    assert companero.id not in entorno_preview.captured["scripts"]
    assert entorno_preview.captured["scripts"] == {1: "perseguir_pelota()"}

    db = entorno_preview.session_local()
    try:
        guardado = db.query(models.Comportamiento).filter_by(
            id=entorno_preview.comportamiento_id
        ).one()
        assert guardado.codigo_python == "perseguir_pelota()"
        assert db.query(models.Partido).count() == 0
    finally:
        db.close()


def test_preview_no_expone_comportamiento_de_otro_club(entorno_preview):
    db = entorno_preview.session_local()
    try:
        otro_usuario = models.User(
            username="otro-user",
            email="otro@example.com",
            hashed_password="x",
        )
        db.add(otro_usuario)
        db.flush()
        otro_club = models.Club(name="Otro FC", photo="otro.png", owner_id=otro_usuario.id)
        db.add(otro_club)
        db.flush()
        otro_comportamiento = models.Comportamiento(
            nombre="Privado",
            codigo_python="perseguir_pelota()",
            club_id=otro_club.id,
        )
        db.add(otro_comportamiento)
        db.commit()
        id_ajeno = otro_comportamiento.id
    finally:
        db.close()

    response = entorno_preview.client.post(
        f"/api/comportamientos/{id_ajeno}/probar"
    )

    assert response.status_code == 404


def test_preview_rechaza_script_guardado_invalido(entorno_preview):
    db = entorno_preview.session_local()
    try:
        db.query(models.Comportamiento).filter_by(
            id=entorno_preview.comportamiento_id
        ).update({"codigo_python": "while True: pass"})
        db.commit()
    finally:
        db.close()

    response = entorno_preview.client.post(
        f"/api/comportamientos/{entorno_preview.comportamiento_id}/probar"
    )

    assert response.status_code == 400
    assert "Script inválido" in response.json()["detail"]


def test_preview_rechaza_usuario_sin_club(entorno_preview):
    entorno_preview.app.dependency_overrides[get_user_jwt] = lambda: SimpleNamespace(id=999)

    response = entorno_preview.client.post(
        f"/api/comportamientos/{entorno_preview.comportamiento_id}/probar"
    )

    assert response.status_code == 403


def test_preview_ejecuta_el_script_con_el_motor_real_en_el_hilo_principal(entorno_preview):
    db = entorno_preview.session_local()
    try:
        comportamiento = db.query(models.Comportamiento).filter_by(
            id=entorno_preview.comportamiento_id
        ).one()
        comportamiento.codigo_python = (
            "for companero in jugadores_propios():\n"
            "    if companero['id'] != id_propio():\n"
            "        if puedo_patear():\n"
            "            pasar_a(companero)\n"
            "        else:\n"
            "            perseguir_pelota()"
        )
        db.commit()
        usuario = db.query(models.User).filter_by(id=entorno_preview.usuario_id).one()

        from motor.ciclo import avanzar_tick as avanzar_tick_real

        entorno_preview.restaurar_motor(avanzar_tick_real)
        resultado = asyncio.run(
            comportamiento_router.probar_comportamiento(
                id_comportamiento=entorno_preview.comportamiento_id,
                db=db,
                current_user=usuario,
            )
        )

        assert resultado.frames[0].jugador.x == CANCHA_ANCHO / 2 - 1.0
        assert resultado.frames[0].companero.x == CANCHA_ANCHO / 2 + 5.0
        assert resultado.frames[1].pelota.x > resultado.frames[0].pelota.x
        assert all(
            frame.companero.x == CANCHA_ANCHO / 2 + 5.0
            for frame in resultado.frames
        )
    finally:
        db.close()
