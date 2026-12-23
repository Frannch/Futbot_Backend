from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import pytest

from app import models
from app.auth.jwt import crear_token_jwt
from app.websoket import amistosos as amistosos_ws
from app.websoket.partidos_activos import listar_partidos_activos


def test_listar_partidos_activos_serializa_participantes_y_marcador():
    partido = SimpleNamespace(
        id=104,
        id_liga=7,
        tipo=models.TipoPartidoEnum.LIGA,
        id_club1=1,
        club1=SimpleNamespace(name="MiClub"),
        id_club2=2,
        club2=SimpleNamespace(name="RivalFC"),
        goles_club1=1,
        goles_club2=0,
        estado=models.EstadoPartidoEnum.INICIADO,
    )
    db = MagicMock()
    (
        db.query.return_value.options.return_value.filter.return_value.all
    ).return_value = [partido]

    resultado = listar_partidos_activos(db, id_club=1)

    assert resultado == [
        {
            "id_partido": 104,
            "id_liga": 7,
            "tipo": "liga",
            "id_club_local": 1,
            "nombre_local": "MiClub",
            "id_club_visitante": 2,
            "nombre_visitante": "RivalFC",
            "goles_local": 1,
            "goles_visitante": 0,
            "estado": "iniciado",
        }
    ]


def test_websocket_partidos_activos_envia_snapshot_inicial(monkeypatch):
    db = MagicMock()
    club = SimpleNamespace(id=1)
    db.query.return_value.filter.return_value.first.return_value = club
    monkeypatch.setattr(amistosos_ws, "SessionLocal", lambda: db)
    monkeypatch.setattr(
        amistosos_ws,
        "listar_partidos_activos_usuario",
        lambda _db, _user_id: [{"id_partido": 104, "estado": "iniciado"}],
    )

    app = FastAPI()
    app.include_router(amistosos_ws.router)
    token = crear_token_jwt({"user_id": 7})
    client = TestClient(app)

    with client.websocket_connect(f"/ws/mis-partidos-activos?token={token}") as socket:
        assert socket.receive_json() == [{"id_partido": 104, "estado": "iniciado"}]

    db.close.assert_called_once()


def test_websocket_partidos_activos_rechaza_token_invalido():
    app = FastAPI()
    app.include_router(amistosos_ws.router)
    client = TestClient(app)

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/mis-partidos-activos?token=invalido"):
            pass