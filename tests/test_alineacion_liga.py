from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.auth.jwt import get_user_jwt
from app.database import Base, get_db
from app.routers import liga as liga_router


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'alineaciones.db'}")
    Base.metadata.create_all(bind=engine)
    sesiones = sessionmaker(bind=engine, autoflush=False)

    def obtener_db():
        db = sesiones()
        try:
            yield db
        finally:
            db.close()

    app = FastAPI()
    app.include_router(liga_router.router)
    app.dependency_overrides[get_db] = obtener_db

    def usuario(request: Request):
        return SimpleNamespace(id=int(request.headers.get("x-user-id", "2")))

    app.dependency_overrides[get_user_jwt] = usuario

    db = sesiones()
    usuarios = [
        models.User(id=i, username=f"usuario{i}", email=f"u{i}@test.com", hashed_password="x")
        for i in (1, 2, 3)
    ]
    clubes = [
        models.Club(id=10, name="Club 10", photo="x", owner_id=1),
        models.Club(id=20, name="Club 20", photo="x", owner_id=2),
        models.Club(id=30, name="Club 30", photo="x", owner_id=3),
    ]
    ligas = [
        models.Ligas(
            id=id_liga,
            name=f"Liga {id_liga}",
            tipo="publica",
            duracion_partido=1,
            cantidad_equipos=4,
            estado="iniciada",
            id_club_creador=10,
        )
        for id_liga in (100, 200)
    ]
    jugadores = [
        models.Jugador(
            id=200 + i,
            name=f"Jugador {i}",
            speed=60,
            strength=60,
            power=60,
            agility=60,
            control=60,
            club_id=20,
        )
        for i in range(1, 7)
    ]
    comportamiento = models.Comportamiento(
        id=70, nombre="Presión", codigo_python="pass", club_id=20
    )
    db.add_all([*usuarios, *clubes, *ligas, *jugadores, comportamiento])
    db.flush()
    convocatorias = []
    for liga, formacion in zip(ligas, (1, 3)):
        convocatoria = models.Convocatoria(
            id_club=20, id_liga=liga.id, formacion_tactica=formacion
        )
        db.add(convocatoria)
        db.flush()
        convocatorias.append(convocatoria)
        db.add_all(
            [
                models.Detalle_Convocatoria(
                    id_convocatoria=convocatoria.id,
                    id_jugador=jugador.id,
                    id_comportamiento=comportamiento.id if indice < 3 else None,
                    rol="titular" if indice < 3 else "suplente",
                )
                for indice, jugador in enumerate(jugadores)
            ]
        )
    db.commit()
    db.close()

    yield SimpleNamespace(
        client=TestClient(app),
        sesiones=sesiones,
        engine=engine,
        ligas=ligas,
    )
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def alineacion(formacion=2, ids=range(201, 207)):
    return {
        "formacion_tactica": formacion,
        "jugadores_convocados": [
            {
                "id_jugador": id_jugador,
                "rol": "titular" if indice < 3 else "suplente",
                **({"comportamiento": "Presión"} if indice < 3 else {}),
            }
            for indice, id_jugador in enumerate(ids)
        ],
    }


def test_consultar_y_actualizar_alineacion_solo_en_su_liga(entorno):
    response = entorno.client.get("/api/ligas/100/alineacion", headers={"x-user-id": "2"})
    assert response.status_code == 200
    assert response.json()["formacion_tactica"] == 1
    assert len(response.json()["jugadores_convocados"]) == 6

    response = entorno.client.put(
        "/api/ligas/100/alineacion",
        json=alineacion(2),
        headers={"x-user-id": "2"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["formacion_tactica"] == 2
    assert len(response.json()["jugadores_convocados"]) == 6

    db = entorno.sesiones()
    actualizada = db.query(models.Convocatoria).filter_by(id_liga=100, id_club=20).one()
    otra_liga = db.query(models.Convocatoria).filter_by(id_liga=200, id_club=20).one()
    assert actualizada.formacion_tactica == 2
    assert otra_liga.formacion_tactica == 3
    assert db.query(models.Detalle_Convocatoria).filter_by(id_convocatoria=actualizada.id).count() == 6
    db.close()


@pytest.mark.parametrize(
    ("body", "expected_status"),
    [
        (alineacion(2, [201, 201, 203, 204, 205, 206]), 400),
        (alineacion(2, [201, 202, 203, 204, 205, 999]), 400),
        (alineacion(433), 422),
    ],
)
def test_actualizar_rechaza_convocatorias_invalidas(entorno, body, expected_status):
    response = entorno.client.put(
        "/api/ligas/100/alineacion", json=body, headers={"x-user-id": "2"}
    )
    assert response.status_code == expected_status


def test_alineacion_requiere_liga_y_membresia(entorno):
    assert entorno.client.get("/api/ligas/999/alineacion").status_code == 404
    assert entorno.client.get(
        "/api/ligas/100/alineacion", headers={"x-user-id": "3"}
    ).status_code == 403
    assert entorno.client.put(
        "/api/ligas/100/alineacion",
        json=alineacion(),
        headers={"x-user-id": "3"},
    ).status_code == 403

