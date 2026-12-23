from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import AsyncMock, call, ANY
from app.schemas import ClubBase
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.auth.jwt import get_user_jwt
from app.database import Base, get_db
from app.routers import liga as liga_router
from app.websoket import ligas as ligas_ws
from app.websoket.ws_manager import ConnectionManager


@pytest.fixture
def entorno_ligas(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'ligas_join.db'}",
        connect_args={"check_same_thread": False, "timeout": 15}, # Se aumentó levemente el timeout de los hilos para evitar sqlite3.OperationalError
    )
    Base.metadata.create_all(bind=engine)
    session_local = sessionmaker(autoflush=False, bind=engine)

    def get_test_db():
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    app = FastAPI()
    app.include_router(liga_router.router)
    app.dependency_overrides[get_db] = get_test_db

    def test_user(request: Request):
        return SimpleNamespace(id=int(request.headers.get("x-user-id", "2")))

    app.dependency_overrides[get_user_jwt] = test_user
    
    # Mocks de WebSockets y serializadores externos para evitar el error 500
    emitter = AsyncMock()
    emitter_ocupacion = AsyncMock()
    monkeypatch.setattr(liga_router, "emitir_inscripcion_liga", emitter)
    monkeypatch.setattr(liga_router, "emitir_cambio_ocupacion", emitter_ocupacion)
    monkeypatch.setattr(liga_router, "obtener_clubes_serializados_por_liga", lambda db, id_liga: [])

    db = session_local()
    owner = models.User(id=1, username="owner", email="owner@example.com", hashed_password="x")
    user_two = models.User(id=2, username="user2", email="user2@example.com", hashed_password="x")
    user_three = models.User(id=3, username="user3", email="user3@example.com", hashed_password="x")
    club_owner = models.Club(id=10, name="Anfitrión", photo="x", owner_id=1)
    club_two = models.Club(id=20, name="Visitante 2", photo="x", owner_id=2)
    club_three = models.Club(id=30, name="Visitante 3", photo="x", owner_id=3)
    liga = models.Ligas(
        id=100,
        name="Liga de prueba",
        tipo="publica",
        password_hash=None,
        duracion_partido=90,
        cantidad_equipos=2,
        estado="espera",
        id_club_creador=club_owner.id,
    )
    convocatoria_inicial = models.Convocatoria(
        id=500, id_liga=liga.id, id_club=club_owner.id, formacion_tactica=1
    )
    comportamiento = models.Comportamiento(
        id=70, nombre="Ofensivo", codigo_python="pass", club_id=club_two.id
    )
    comportamiento_tres = models.Comportamiento(
        id=71, nombre="Ofensivo", codigo_python="pass", club_id=club_three.id
    )
    jugadores = [
        models.Jugador(
            id=200 + i,
            name=f"Jugador {i}",
            speed=60,
            strength=60,
            power=60,
            agility=60,
            control=60,
            club_id=club_two.id,
        )
        for i in range(1, 7)
    ]
    jugadores_tres = [
        models.Jugador(
            id=300 + i,
            name=f"Jugador 3-{i}",
            speed=60,
            strength=60,
            power=60,
            agility=60,
            control=60,
            club_id=club_three.id,
        )
        for i in range(1, 7)
    ]
    db.add_all(
        [owner, user_two, user_three, club_owner, club_two, club_three, liga,
         convocatoria_inicial, comportamiento, comportamiento_tres,
         *jugadores, *jugadores_tres]
    )
    db.commit()
    db.close()

    client = TestClient(app, raise_server_exceptions=False)
    yield SimpleNamespace(
        client=client,
        session_local=session_local,
        emitter=emitter,
        emitter_ocupacion=emitter_ocupacion,
        engine=engine,
    )
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def convocatoria_valida(base=201):
    return {
        "formacion_tactica": 1,
        "jugadores_convocados": [
            {"id_jugador": base, "rol": "titular", "comportamiento": "Ofensivo"},
            {"id_jugador": base + 1, "rol": "titular", "comportamiento": "Ofensivo"},
            {"id_jugador": base + 2, "rol": "titular", "comportamiento": "Ofensivo"},
            {"id_jugador": base + 3, "rol": "suplente"},
            {"id_jugador": base + 4, "rol": "suplente"},
            {"id_jugador": base + 5, "rol": "suplente"},
        ],
    }


def inscribir(entorno, liga_id=100, user_id=2, body=None):
    return entorno.client.post(
        f"/api/ligas/{liga_id}/unirse",
        json=body or convocatoria_valida(),
        headers={"x-user-id": str(user_id)},
    )


def test_unirse_liga_guarda_convocatoria_y_emite_eventos(entorno_ligas):
    response = inscribir(entorno_ligas)

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["id_liga"] == 100
    assert data["id_club"] == 20
    assert data["nombre_club"] == "Visitante 2"
    assert len(data["jugadores_convocados"]) == 6

    db = entorno_ligas.session_local()
    convocatoria = (
        db.query(models.Convocatoria)
        .filter_by(id_liga=100, id_club=20)
        .one()
    )
    assert convocatoria.formacion_tactica == 1
    assert db.query(models.Detalle_Convocatoria).filter_by(
        id_convocatoria=convocatoria.id
    ).count() == 6
    db.close()

    entorno_ligas.emitter.assert_awaited_once_with(
        id_liga=100,
        cupos_ocupados=2,
        liga_completa=True,
        lista_liga=ANY,
    )
    entorno_ligas.emitter_ocupacion.assert_awaited_once_with(ANY, 100)


@pytest.mark.asyncio
async def test_emitir_inscripcion_liga_notifica_solo_sockets_de_esa_liga(monkeypatch):
    manager = ConnectionManager()
    monkeypatch.setattr(ligas_ws, "manager", manager)
    socket_liga_100 = AsyncMock()
    socket_liga_200 = AsyncMock()

    await manager.connect_leagues(socket_liga_100, liga_id=100)
    await manager.connect_leagues(socket_liga_200, liga_id=200)

    assert manager.active_league_connections == {
        100: {socket_liga_100},
        200: {socket_liga_200},
    }
    socket_liga_100.accept.assert_awaited_once()
    socket_liga_200.accept.assert_awaited_once()

    await ligas_ws.emitir_inscripcion_liga(
        id_liga=100,
        cupos_ocupados=2,
        liga_completa=True,
        lista_liga=[{"name": "Anfitrión", "photo": "x"}],
    )

    assert socket_liga_100.send_json.await_args_list == [
        call(
            {
                "tipo": "evento_liga_actualizada",
                "id_liga": 100,
                "cupos_ocupados": 2,
                "lista_liga": [{"name": "Anfitrión", "photo": "x"}],
            }
        ),
        call(
            {
                "tipo": "evento_liga_no_disponible",
                "id_liga": 100,
                "motivo": "completa",
            }
        ),
    ]
    socket_liga_200.send_json.assert_not_awaited()


@pytest.mark.asyncio
async def test_emitir_inscripcion_liga_omite_evento_completa_si_quedan_cupos(monkeypatch):
    manager = ConnectionManager()
    monkeypatch.setattr(ligas_ws, "manager", manager)
    socket = AsyncMock()
    await manager.connect_leagues(socket, liga_id=100)

    await ligas_ws.emitir_inscripcion_liga(
        id_liga=100,
        cupos_ocupados=2,
        liga_completa=False,
        lista_liga=[],
    )

    socket.send_json.assert_awaited_once_with(
        {
            "tipo": "evento_liga_actualizada",
            "id_liga": 100,
            "cupos_ocupados": 2,
            "lista_liga": [],
        }
    )


@pytest.mark.asyncio
async def test_desconectar_saca_socket_del_grupo_de_la_liga(monkeypatch):
    manager = ConnectionManager()
    monkeypatch.setattr(ligas_ws, "manager", manager)
    socket = AsyncMock()
    await manager.connect_leagues(socket, liga_id=100)

    manager.disconnect_leagues(socket, liga_id=100)
    await ligas_ws.emitir_inscripcion_liga(
        id_liga=100,
        cupos_ocupados=2,
        liga_completa=False,
        lista_liga=[],
    )

    assert 100 not in manager.active_league_connections
    socket.send_json.assert_not_awaited()


def test_unirse_rechaza_liga_inexistente(entorno_ligas):
    assert inscribir(entorno_ligas, liga_id=999).status_code == 404


def test_unirse_rechaza_liga_no_en_espera(entorno_ligas):
    db = entorno_ligas.session_local()
    db.query(models.Ligas).filter_by(id=100).update({"estado": "iniciada"})
    db.commit()
    db.close()

    response = inscribir(entorno_ligas)
    assert response.status_code == 409
    assert "espera" in response.json()["detail"]


def test_unirse_rechaza_cupo_lleno_antes_de_validar_clave(entorno_ligas):
    db = entorno_ligas.session_local()
    db.query(models.Ligas).filter_by(id=100).update({"cantidad_equipos": 1})
    db.commit()
    db.close()

    response = inscribir(entorno_ligas, body={"contrasenia": "incorrecta", **convocatoria_valida()})
    assert response.status_code == 403


def test_unirse_liga_privada_rechaza_clave_incorrecta(entorno_ligas):
    from app.routers.user import hash_password

    db = entorno_ligas.session_local()
    db.query(models.Ligas).filter_by(id=100).update(
        {"tipo": "privada", "password_hash": hash_password("correcta")}
    )
    db.commit()
    db.close()

    response = inscribir(
        entorno_ligas,
        body={"contrasenia": "incorrecta", **convocatoria_valida()},
    )
    assert response.status_code == 401


def test_unirse_rechaza_club_ya_inscripto(entorno_ligas):
    db = entorno_ligas.session_local()
    db.query(models.Ligas).filter_by(id=100).update({"cantidad_equipos": 3})
    db.add(models.Convocatoria(id_liga=100, id_club=20, formacion_tactica=1))
    db.commit()
    db.close()

    response = inscribir(entorno_ligas)
    assert response.status_code == 409


def test_unirse_rechaza_suplente_con_comportamiento_y_no_guarda(entorno_ligas):
    body = convocatoria_valida()
    body["jugadores_convocados"][3]["comportamiento"] = "Ofensivo"

    response = inscribir(entorno_ligas, body=body)
    assert response.status_code == 400
    assert "suplente" in response.json()["detail"]

    db = entorno_ligas.session_local()
    assert db.query(models.Convocatoria).filter_by(id_club=20).count() == 0
    db.close()
    entorno_ligas.emitter.assert_not_awaited()


def test_dos_clubes_compiten_por_ultimo_cupo(entorno_ligas):
    def request_join(user_id, first_player):
        return entorno_ligas.client.post(
            "/api/ligas/100/unirse",
            json=convocatoria_valida(first_player),
            headers={"x-user-id": str(user_id)},
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda args: request_join(*args), [(2, 201), (3, 301)]))

    assert sorted(response.status_code for response in responses) == [200, 403]
    db = entorno_ligas.session_local()
    assert db.query(models.Convocatoria).filter_by(id_liga=100).count() == 2
    db.close()
