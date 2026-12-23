from collections.abc import Generator
from dataclasses import replace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.auth.jwt import crear_token_jwt
from app.database import Base, get_db
from app.routers.partidos import router as partidos_router
from app.websoket import partido as partido_ws
from motor.estado import Jugador, Partido, Pelota


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _jugador_db(id_jugador: int, id_club: int) -> models.Jugador:
    return models.Jugador(
        id=id_jugador,
        name=f"Jugador {id_jugador}",
        speed=60,
        strength=60,
        power=60,
        agility=60,
        control=60,
        club_id=id_club,
    )


def _jugador_motor(id_jugador: int, equipo: int, x: float) -> Jugador:
    return Jugador(
        id=id_jugador,
        equipo=equipo,
        x=x,
        y=30.0,
        speed=60,
        strength=60,
        power=60,
        agility=60,
        control=60,
    )


@pytest.fixture
def partido_api_client() -> Generator[dict, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session_local = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )
    Base.metadata.create_all(bind=engine)

    with testing_session_local() as db:
        owner = models.User(
            username="partido_owner",
            email="partido_owner@example.com",
            hashed_password="hash",
        )
        rival = models.User(
            username="partido_rival",
            email="partido_rival@example.com",
            hashed_password="hash",
        )
        espectador = models.User(
            username="partido_espectador",
            email="partido_espectador@example.com",
            hashed_password="hash",
        )
        db.add_all([owner, rival, espectador])
        db.commit()
        db.refresh(owner)
        db.refresh(rival)
        db.refresh(espectador)

        club_owner = models.Club(
            name="Club Owner",
            photo="owner.jpg",
            owner_id=owner.id,
        )
        club_rival = models.Club(
            name="Club Rival",
            photo="rival.jpg",
            owner_id=rival.id,
        )
        db.add_all([club_owner, club_rival])
        db.commit()
        db.refresh(club_owner)
        db.refresh(club_rival)

        db.add_all(
            [_jugador_db(id_jugador, club_owner.id) for id_jugador in range(1, 8)]
            + [_jugador_db(id_jugador, club_rival.id) for id_jugador in range(11, 17)]
        )
        db.commit()

        comportamiento_a = models.Comportamiento(
            nombre="Presionar",
            codigo_python="presionar()",
            club_id=club_owner.id,
        )
        comportamiento_nuevo = models.Comportamiento(
            nombre="Defender",
            codigo_python="defender()",
            club_id=club_owner.id,
        )
        comportamiento_rival = models.Comportamiento(
            nombre="Atrasar",
            codigo_python="atrasar()",
            club_id=club_rival.id,
        )
        db.add_all([comportamiento_a, comportamiento_nuevo, comportamiento_rival])
        db.commit()
        db.refresh(comportamiento_a)
        db.refresh(comportamiento_nuevo)
        db.refresh(comportamiento_rival)

        partido = models.Partido(
            id_club1=club_owner.id,
            id_club2=club_rival.id,
            tipo=models.TipoPartidoEnum.AMISTOSO,
            estado=models.EstadoPartidoEnum.INICIADO,
        )
        db.add(partido)
        db.commit()
        db.refresh(partido)

        jugadores_motor = {
            id_jugador: _jugador_motor(id_jugador, 0, 5.0 + id_jugador)
            for id_jugador in range(1, 7)
        }
        jugadores_motor.update(
            {
                id_jugador: _jugador_motor(id_jugador, 1, 80.0 + id_jugador)
                for id_jugador in range(11, 17)
            }
        )
        estado = Partido(
            tick=0,
            ticks_totales=600,
            jugadores={
                id_jugador: jugadores_motor[id_jugador]
                for id_jugador in (1, 2, 3, 11, 12, 13)
            },
            pelota=Pelota(50.0, 30.0, 0.0, 0.0),
            marcador=[0, 0],
            posiciones_iniciales={
                id_jugador: (jugador.x, jugador.y)
                for id_jugador, jugador in jugadores_motor.items()
                if id_jugador in (1, 2, 3, 11, 12, 13)
            },
        )
        runtime = partido_ws.PartidoAmistoso(
            id_solicitud=99,
            estado=estado,
            scripts={
                1: "presionar()",
                2: "presionar()",
                3: "presionar()",
                11: "atrasar()",
                12: "atrasar()",
                13: "atrasar()",
            },
            jugadores=jugadores_motor,
            suplentes={0: [4, 5, 6], 1: [14, 15, 16]},
            formaciones={0: 433, 1: 352},
            id_partido=partido.id,
        )
        partido_ws.registrar_partido_en_memoria(runtime)

        ids = {
            "partido": partido.id,
            "club_owner": club_owner.id,
            "club_rival": club_rival.id,
            "comportamiento_nuevo": comportamiento_nuevo.id,
            "comportamiento_rival": comportamiento_rival.id,
            "owner": owner.id,
            "rival": rival.id,
            "espectador": espectador.id,
        }
        tokens = {
            "owner": crear_token_jwt({"user_id": owner.id}),
            "rival": crear_token_jwt({"user_id": rival.id}),
            "espectador": crear_token_jwt({"user_id": espectador.id}),
        }

    def override_get_db() -> Generator[Session, None, None]:
        with testing_session_local() as db:
            yield db

    test_app = FastAPI()
    test_app.include_router(partidos_router)
    test_app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(test_app) as client:
            yield {
                "client": client,
                "runtime": runtime,
                "ids": ids,
                "tokens": tokens,
            }
    finally:
        partido_ws.quitar_partido_en_memoria(runtime)
        test_app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_pausas_del_partido_son_cuarto_medio_y_tres_cuartos(partido_api_client):
    runtime = partido_api_client["runtime"]

    assert partido_ws.pausas_del_partido(runtime) == [150, 300, 450]

def test_put_comportamiento_reemplaza_script_en_ram(partido_api_client):
    client = partido_api_client["client"]
    runtime = partido_api_client["runtime"]
    ids = partido_api_client["ids"]
    token = partido_api_client["tokens"]["owner"]

    response = client.put(
        f"/api/partidos/{ids['partido']}/jugadores/1/comportamiento",
        json={"id_comportamiento": ids["comportamiento_nuevo"]},
        headers=_auth(token),
    )

    assert response.status_code == 200
    assert response.json() == {
        "id_partido": ids["partido"],
        "id_jugador": 1,
        "id_comportamiento": ids["comportamiento_nuevo"],
        "nombre": "Defender",
        "mensaje": "Comportamiento actualizado para el próximo tick.",
    }
    assert runtime.scripts[1] == "defender()"


def test_put_comportamiento_permite_buscar_por_nombre(partido_api_client):
    client = partido_api_client["client"]
    runtime = partido_api_client["runtime"]
    ids = partido_api_client["ids"]
    token = partido_api_client["tokens"]["owner"]

    response = client.put(
        f"/api/partidos/{ids['partido']}/jugadores/2/comportamiento",
        json={"nombre": "Defender"},
        headers=_auth(token),
    )

    assert response.status_code == 200
    assert runtime.scripts[2] == "defender()"


def test_put_comportamiento_rechaza_jugador_de_otro_club(partido_api_client):
    client = partido_api_client["client"]
    ids = partido_api_client["ids"]
    token = partido_api_client["tokens"]["rival"]

    response = client.put(
        f"/api/partidos/{ids['partido']}/jugadores/1/comportamiento",
        json={"nombre": "Atrasar"},
        headers=_auth(token),
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "El jugador no pertenece a tu club."


def test_put_comportamiento_rechaza_usuario_sin_club(partido_api_client):
    client = partido_api_client["client"]
    ids = partido_api_client["ids"]
    token = partido_api_client["tokens"]["espectador"]

    response = client.put(
        f"/api/partidos/{ids['partido']}/jugadores/1/comportamiento",
        json={"nombre": "Presionar"},
        headers=_auth(token),
    )

    assert response.status_code == 403


def test_put_comportamiento_rechaza_comportamiento_de_otro_club(partido_api_client):
    client = partido_api_client["client"]
    ids = partido_api_client["ids"]
    token = partido_api_client["tokens"]["owner"]

    response = client.put(
        f"/api/partidos/{ids['partido']}/jugadores/1/comportamiento",
        json={"id_comportamiento": ids["comportamiento_rival"]},
        headers=_auth(token),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == (
        "El comportamiento no existe o no pertenece a tu club."
    )


def test_put_comportamiento_rechaza_payload_sin_selector(partido_api_client):
    client = partido_api_client["client"]
    ids = partido_api_client["ids"]
    token = partido_api_client["tokens"]["owner"]

    response = client.put(
        f"/api/partidos/{ids['partido']}/jugadores/1/comportamiento",
        json={},
        headers=_auth(token),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Debes indicar id_comportamiento o nombre."


def test_put_comportamiento_rechaza_jugador_que_no_participa(partido_api_client):
    client = partido_api_client["client"]
    ids = partido_api_client["ids"]
    token = partido_api_client["tokens"]["owner"]

    response = client.put(
        f"/api/partidos/{ids['partido']}/jugadores/7/comportamiento",
        json={"nombre": "Defender"},
        headers=_auth(token),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "El jugador no participa de este partido."


def test_post_sustitucion_queda_encolada_para_la_primera_pausa(partido_api_client):
    client = partido_api_client["client"]
    runtime = partido_api_client["runtime"]
    ids = partido_api_client["ids"]
    token = partido_api_client["tokens"]["owner"]

    response = client.post(
        f"/api/partidos/{ids['partido']}/sustituciones",
        json={"id_jugador_sale": 1, "id_jugador_entra": 4},
        headers=_auth(token),
    )

    assert response.status_code == 200
    assert response.json() == {
        "id_partido": ids["partido"],
        "id_jugador_sale": 1,
        "id_jugador_entra": 4,
        "tick_aplicacion": 150,
        "mensaje": "Sustitución encolada para la pausa del tick 150.",
    }
    assert len(runtime.cambios_pendientes) == 1
    assert runtime.cambios_pendientes[0].id_jugador_sale == 1
    assert runtime.cambios_pendientes[0].id_jugador_entra == 4


def test_sustituciones_pendientes_se_aplican_en_el_estado(partido_api_client):
    client = partido_api_client["client"]
    runtime = partido_api_client["runtime"]
    ids = partido_api_client["ids"]
    token = partido_api_client["tokens"]["owner"]

    client.post(
        f"/api/partidos/{ids['partido']}/sustituciones",
        json={"id_jugador_sale": 1, "id_jugador_entra": 4},
        headers=_auth(token),
    )
    partido_ws.aplicar_sustituciones_pendientes(runtime)

    assert 1 not in runtime.estado.jugadores
    assert 4 in runtime.estado.jugadores
    assert runtime.scripts[4] == "presionar()"
    assert 4 not in runtime.suplentes[0]
    assert runtime.cambios_pendientes == []


def test_post_sustitucion_avanza_a_la_siguiente_pausa(partido_api_client):
    client = partido_api_client["client"]
    runtime = partido_api_client["runtime"]
    ids = partido_api_client["ids"]
    token = partido_api_client["tokens"]["owner"]
    runtime.pausas_procesadas.add(150)

    response = client.post(
        f"/api/partidos/{ids['partido']}/sustituciones",
        json={"id_jugador_sale": 2, "id_jugador_entra": 5},
        headers=_auth(token),
    )

    assert response.status_code == 200
    assert response.json()["tick_aplicacion"] == 300


def test_post_sustitucion_rechaza_segundo_cambio_en_la_misma_pausa(
    partido_api_client,
):
    client = partido_api_client["client"]
    ids = partido_api_client["ids"]
    token = partido_api_client["tokens"]["owner"]

    primera = client.post(
        f"/api/partidos/{ids['partido']}/sustituciones",
        json={"id_jugador_sale": 1, "id_jugador_entra": 4},
        headers=_auth(token),
    )
    segunda = client.post(
        f"/api/partidos/{ids['partido']}/sustituciones",
        json={"id_jugador_sale": 2, "id_jugador_entra": 5},
        headers=_auth(token),
    )

    assert primera.status_code == 200
    assert segunda.status_code == 409
    assert segunda.json()["detail"] == "Solo se permite una sustitución por pausa."


def test_post_sustitucion_rechaza_si_no_quedan_pausas(partido_api_client):
    client = partido_api_client["client"]
    runtime = partido_api_client["runtime"]
    ids = partido_api_client["ids"]
    token = partido_api_client["tokens"]["owner"]
    runtime.estado = replace(runtime.estado, tick=450)
    runtime.pausas_procesadas.update({150, 300, 450})

    response = client.post(
        f"/api/partidos/{ids['partido']}/sustituciones",
        json={"id_jugador_sale": 1, "id_jugador_entra": 4},
        headers=_auth(token),
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "No quedan pausas disponibles en este partido."
    )


def test_post_sustitucion_rechaza_suplente_inexistente(partido_api_client):
    client = partido_api_client["client"]
    ids = partido_api_client["ids"]
    token = partido_api_client["tokens"]["owner"]

    response = client.post(
        f"/api/partidos/{ids['partido']}/sustituciones",
        json={"id_jugador_sale": 1, "id_jugador_entra": 2},
        headers=_auth(token),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "El jugador que entra ya está en cancha."
