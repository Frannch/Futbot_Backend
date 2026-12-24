import asyncio
from collections.abc import Generator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.websockets import WebSocketDisconnect

from app import models
from app.auth.jwt import crear_token_jwt
from app.database import Base
from app.websoket import partido as partido_ws
from app.websoket import espectadores
from motor.estado import Jugador, Partido, Pelota


@pytest.fixture
def entorno_espectadores(monkeypatch) -> Generator[dict, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_local = sessionmaker(bind=engine, expire_on_commit=False)
    db = session_local()
    users = [
        models.User(username=f"fan{i}", email=f"fan{i}@test.local", hashed_password="x")
        for i in range(3)
    ]
    db.add_all(users)
    db.flush()
    clubs = [
        models.Club(
            name=f"Club{i}",
            photo=f"static/uploads/club{i}.jpg",
            owner_id=users[i].id,
        )
        for i in range(2)
    ]
    db.add_all(clubs)
    db.flush()
    partido = models.Partido(
        id_club1=clubs[0].id,
        id_club2=clubs[1].id,
        tipo=models.TipoPartidoEnum.AMISTOSO,
        estado=models.EstadoPartidoEnum.INICIADO,
    )
    db.add(partido)
    db.commit()

    jugador_local = Jugador(1, 0, 10.0, 30.0, 60, 60, 60, 60, 60)
    jugador_visitante = Jugador(2, 1, 90.0, 30.0, 60, 60, 60, 60, 60)
    runtime = type("Runtime", (), {})()
    runtime.id_partido = partido.id
    runtime.id_liga = None
    runtime.id_solicitud = 50
    runtime.estado = Partido(
        tick=12,
        ticks_totales=600,
        jugadores={1: jugador_local, 2: jugador_visitante},
        pelota=Pelota(50.0, 30.0, 0.1, 0.0),
        marcador=[1, 0],
        posiciones_iniciales={1: (10.0, 30.0), 2: (90.0, 30.0)},
    )
    runtime.formaciones = {0: 433, 1: 352}
    runtime.suplentes = {0: [3], 1: [4]}

    monkeypatch.setattr(espectadores, "SessionLocal", session_local)
    espectadores._partidos_activos.clear()
    espectadores._espectadores.clear()
    espectadores._conexiones_listado.clear()
    espectadores._partidos_activos[partido.id] = runtime

    app = FastAPI()
    app.include_router(espectadores.router)
    client = TestClient(app)
    client.__enter__()

    yield {
        "client": client,
        "db": db,
        "engine": engine,
        "partido": partido,
        "clubs": clubs,
        "runtime": runtime,
    }

    espectadores._partidos_activos.clear()
    espectadores._espectadores.clear()
    espectadores._conexiones_listado.clear()
    client.__exit__(None, None, None)
    db.close()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_catalogo_solo_muestra_partidos_registrados_por_el_motor(entorno_espectadores):
    env = entorno_espectadores
    token = crear_token_jwt({"user_id": 1})

    with env["client"].websocket_connect(
        f"/websocket/partidos-en-vivo?token={token}"
    ) as socket:
        catalogo = socket.receive_json()
        assert catalogo["tipo"] == "PARTIDOS_EN_VIVO"
        assert catalogo["partidos"] == [
            {
                "id_partido": env["partido"].id,
                "tipo": "amistoso",
                "club_local": {"id": env["clubs"][0].id, "nombre": "Club0"},
                "club_visitante": {"id": env["clubs"][1].id, "nombre": "Club1"},
                "marcador": [0, 0],
            }
        ]

        env["client"].portal.call(
            espectadores.registrar_partido_activo,
            env["partido"].id + 1,
            env["runtime"],
        )
        evento = socket.receive_json()
        assert evento == {
            "tipo": "PARTIDO_DISPONIBLE",
            "id_partido": env["partido"].id + 1,
        }


@pytest.mark.parametrize("user_id", [1, 2])
def test_director_de_club_recibe_base_estado_y_ticks_en_vivo(
    entorno_espectadores, user_id
):
    env = entorno_espectadores
    token = crear_token_jwt({"user_id": user_id})

    with env["client"].websocket_connect(
        f"/websocket/partidos/{env['partido'].id}?token={token}"
    ) as socket:
        base = socket.receive_json()
        estado = socket.receive_json()
        assert base["tipo"] == "PARTIDO_INICIAL"
        assert base["puede_dirigir"] is True
        assert base["tick"] == 12
        assert base["clubes"]["local"]["nombre"] == "Club0"
        assert base["clubes"]["local"]["escudo"] == "/static/uploads/club0.jpg"
        assert base["clubes"]["visitante"]["escudo"] == "/static/uploads/club1.jpg"
        assert base["alineaciones"]["visitante"]["titulares"] == [2]
        assert estado["tipo"] == "PARTIDO_ESTADO"
        assert estado["id_partido"] == env["partido"].id
        assert estado["tick"] == 12

        tick = {"tipo": "PARTIDO_TICK", "id_partido": env["partido"].id, "tick": 13}
        env["client"].portal.call(
            partido_ws._enviar_a_usuarios,
            (),
            tick,
        )
        assert socket.receive_json() == tick

    assert env["partido"].id not in espectadores._espectadores


def test_espectador_sin_club_participante_no_puede_dirigir(entorno_espectadores):
    env = entorno_espectadores
    mensaje = espectadores._mensaje_inicial(
        env["partido"],
        env["runtime"],
        usuario_id=3,
    )
    assert mensaje["puede_dirigir"] is False


def test_partido_no_registrado_devuelve_404_y_cierra(entorno_espectadores):
    env = entorno_espectadores
    token = crear_token_jwt({"user_id": 1})
    espectadores._partidos_activos.clear()

    with env["client"].websocket_connect(
        f"/websocket/partidos/{env['partido'].id}?token={token}"
    ) as socket:
        assert socket.receive_json()["codigo"] == 404
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()

    assert closed.value.code == espectadores.CODIGO_PARTIDO_NO_DISPONIBLE


def test_cola_lenta_descarta_estado_antiguo():
    match_id = 789123
    cola: asyncio.Queue[dict] = asyncio.Queue(maxsize=2)
    espectadores._espectadores[match_id] = {cola}
    try:
        for tick in (1, 2, 3):
            espectadores.publicar_estado(match_id, {"tick": tick})
        assert cola.get_nowait() == {"tick": 2}
        assert cola.get_nowait() == {"tick": 3}
    finally:
        espectadores._espectadores.pop(match_id, None)
