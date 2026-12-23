import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.websockets import WebSocketDisconnect

from app import models
from app.auth.jwt import crear_token_jwt
from app.database import Base
from app.main import app
from app.websoket import ws_ligas

# base en memoria para no tocar usuarios.db
engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
)
Sesion = sessionmaker(bind=engine, autoflush=False, autocommit=False)


@pytest.fixture
def db(monkeypatch):
    Base.metadata.create_all(bind=engine)
    # el socket abre su propia sesion: lo apuntamos a la base de prueba
    monkeypatch.setattr(ws_ligas, "SessionLocal", Sesion)
    sesion = Sesion()
    yield sesion
    sesion.close()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client(db):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def enviados(monkeypatch):
    # reemplazamos el broadcast por uno que solo anota lo que se mandaria
    lista = []

    async def falso(message, liga_id=None):
        lista.append((message, liga_id))

    monkeypatch.setattr(ws_ligas.manager, "broadcast_leagues", falso)
    return lista


def token_valido(user_id=1):
    return crear_token_jwt({"sub": "test", "user_id": user_id})


def crear_liga(db, nombre, cantidad=4, inscriptos=1, estado="espera", privada=False):
    clubes = []
    for i in range(inscriptos):
        user = models.User(
            username=f"{nombre}{i}", email=f"{nombre}{i}@mail.com", hashed_password="x"
        )
        db.add(user)
        db.flush()
        club = models.Club(name=f"{nombre}-club{i}", photo="x.jpg", owner_id=user.id)
        db.add(club)
        db.flush()
        clubes.append(club)

    liga = models.Ligas(
        name=nombre,
        tipo="privada" if privada else "publica",
        password_hash="hash-secreto" if privada else None,
        duracion_partido=5,
        cantidad_equipos=cantidad,
        estado=estado,
        id_club_creador=clubes[0].id,
    )
    db.add(liga)
    db.flush()
    for club in clubes:
        db.add(models.Convocatoria(id_club=club.id, id_liga=liga.id, formacion_tactica=1))
    db.commit()
    return liga


def agregar_inscripto(db, liga, nombre):
    user = models.User(username=nombre, email=f"{nombre}@mail.com", hashed_password="x")
    db.add(user)
    db.flush()
    club = models.Club(name=f"{nombre}-club", photo="x.jpg", owner_id=user.id)
    db.add(club)
    db.flush()
    conv = models.Convocatoria(id_club=club.id, id_liga=liga.id, formacion_tactica=1)
    db.add(conv)
    db.commit()
    return conv


# test de canal

def test_listado_con_cupos(client, db):
    crear_liga(db, "Norte", cantidad=4, inscriptos=3)
    with client.websocket_connect(f"/ws/ligas?token={token_valido()}") as ws:
        msg = ws.receive_json()
    assert msg["tipo"] == "listado"
    assert len(msg["ligas"]) == 1
    assert msg["ligas"][0]["cupos_ocupados"] == 3


def test_listado_vacio_no_es_error(client, db):
    with client.websocket_connect(f"/ws/ligas?token={token_valido()}") as ws:
        msg = ws.receive_json()
    assert msg == {"tipo": "listado", "ligas": []}


def test_lista_ligas_llenas_y_en_curso_hasta_finalizar(client, db):
    crear_liga(db, "Llena", cantidad=4, inscriptos=4)
    crear_liga(db, "Arrancada", estado="iniciada")
    crear_liga(db, "Finalizada", estado="finalizada")
    crear_liga(db, "Libre")
    with client.websocket_connect(f"/ws/ligas?token={token_valido()}") as ws:
        nombres = [l["nombre"] for l in ws.receive_json()["ligas"]]
    assert set(nombres) == {"Arrancada", "Libre", "Llena"}


def test_listado_nunca_manda_la_contrasena(client, db):
    crear_liga(db, "Secreta", privada=True)
    with client.websocket_connect(f"/ws/ligas?token={token_valido()}") as ws:
        crudo = json.dumps(ws.receive_json())
    assert "hash-secreto" not in crudo
    assert "password" not in crudo
    assert '"es_privada": true' in crudo


@pytest.mark.parametrize("url", ["/ws/ligas", "/ws/ligas?token=cualquiera"])
def test_rechaza_sin_token_o_token_roto(client, db, url):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(url) as ws:
            ws.receive_json()


def test_ignora_lo_que_manda_el_cliente(client, db):
    with client.websocket_connect(f"/ws/ligas?token={token_valido()}") as ws:
        ws.receive_json()                    # el listado
        ws.send_text("hola, me escuchas?")   # no tiene que pasar nada
        ws.send_text('{"tipo": "unirse", "id_liga": 1}')
        # la conexion sigue viva: le llega lo que se difunde despues
        client.portal.call(
            ws_ligas.manager.broadcast_leagues, {"tipo": "ping"}, ws_ligas.SALA_LISTADO
        )
        assert ws.receive_json() == {"tipo": "ping"}


# test de emisiones

def test_emite_liga_creada_sin_contrasena(db, enviados):
    liga = crear_liga(db, "Nueva", privada=True)
    asyncio.run(ws_ligas.emitir_liga_creada(db, liga))

    mensaje, sala = enviados[0]
    assert sala is None
    assert mensaje["tipo"] == "evento_liga_creada"
    assert mensaje["liga"]["cupos_ocupados"] == 1
    assert "hash-secreto" not in json.dumps(mensaje)


def test_unirse_emite_actualizada(db, enviados):
    liga = crear_liga(db, "Media", cantidad=4, inscriptos=1)
    agregar_inscripto(db, liga, "nuevo")
    asyncio.run(ws_ligas.emitir_cambio_ocupacion(db, liga.id))

    assert enviados[0][0] == {
        "tipo": "evento_liga_actualizada",
        "id_liga": liga.id,
        "cupos_ocupados": 2,
    }


def test_completarse_sigue_visible_en_el_listado(db, enviados):
    liga = crear_liga(db, "CasiLlena", cantidad=4, inscriptos=3)
    agregar_inscripto(db, liga, "ultimo")
    asyncio.run(ws_ligas.emitir_cambio_ocupacion(db, liga.id))

    assert enviados[0][0] == {
        "tipo": "evento_liga_actualizada",
        "id_liga": liga.id,
        "cupos_ocupados": 4,
    }


def test_abandonar_una_llena_la_vuelve_a_mandar_entera(db, enviados):
    liga = crear_liga(db, "Liberada", cantidad=4, inscriptos=3)   # quedo 3/4 tras el abandono
    asyncio.run(ws_ligas.emitir_cambio_ocupacion(db, liga.id, por_abandono=True))

    mensaje, _ = enviados[0]
    assert mensaje["tipo"] == "evento_liga_creada"
    assert mensaje["liga"]["cupos_ocupados"] == 3


def test_liga_que_no_esta_en_espera_no_emite(db, enviados):
    liga = crear_liga(db, "Jugando", estado="iniciada")
    asyncio.run(ws_ligas.emitir_cambio_ocupacion(db, liga.id))
    assert enviados == []


def test_listado_manda_solo_la_primera_pagina(client, db):
    for i in range(ws_ligas.TAMANIO_PAGINA + 5):
        crear_liga(db, f"Liga{i}")
    with client.websocket_connect(f"/ws/ligas?token={token_valido()}") as ws:
        msg = ws.receive_json()
    assert len(msg["ligas"]) == ws_ligas.TAMANIO_PAGINA


def test_liga_borrada_emite_eliminada(db, enviados):
    asyncio.run(ws_ligas.emitir_cambio_ocupacion(db, 999))

    assert enviados[0][0] == {
        "tipo": "evento_liga_no_disponible",
        "id_liga": 999,
        "motivo": "eliminada",
    }