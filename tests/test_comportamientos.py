from collections.abc import Generator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.auth.jwt import crear_token_jwt
from app.database import Base, get_db
from app.routers.comportamiento import router as comportamientos_router


@pytest.fixture
def comportamiento_test_client() -> Generator[
    tuple[TestClient, sessionmaker[Session], str, int], None, None
]:
    # La base SQLite en memoria mantiene las pruebas aisladas de usuarios.db.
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
        user = models.User(
            username="comportamiento_owner",
            email="comportamiento_owner@example.com",
            hashed_password="hash-de-prueba",
        )
        otro_usuario = models.User(
            username="otro_owner",
            email="otro_owner@example.com",
            hashed_password="hash-de-prueba",
        )
        db.add_all([user, otro_usuario])
        db.commit()
        db.refresh(user)
        db.refresh(otro_usuario)

        club = models.Club(
            name="Club dueño",
            photo="club-dueno.jpg",
            owner_id=user.id,
        )
        otro_club = models.Club(
            name="Otro club",
            photo="otro-club.jpg",
            owner_id=otro_usuario.id,
        )
        db.add_all([club, otro_club])
        db.commit()
        db.refresh(club)
        db.refresh(otro_club)

        db.add_all(
            [
                models.Comportamiento(
                    nombre="Presionar",
                    codigo_python="presionar()",
                    club_id=club.id,
                ),
                models.Comportamiento(
                    nombre="Defender",
                    codigo_python="defender()",
                    club_id=club.id,
                ),
                models.Comportamiento(
                    nombre="Privado de otro club",
                    codigo_python="privado()",
                    club_id=otro_club.id,
                ),
            ]
        )
        db.commit()

        user_id = user.id

    def override_get_db() -> Generator[Session, None, None]:
        with testing_session_local() as db:
            yield db

    test_app = FastAPI()
    test_app.include_router(comportamientos_router)
    test_app.dependency_overrides[get_db] = override_get_db

    token = crear_token_jwt({"sub": "comportamiento_owner", "user_id": user_id})
    with TestClient(test_app) as client:
        yield client, testing_session_local, token, user_id

    test_app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_lista_solo_comportamientos_del_club_del_usuario(comportamiento_test_client):
    client, _session_factory, token, _user_id = comportamiento_test_client

    response = client.get(
        "/api/comportamientos",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    assert response.json() == {
        "comportamientos": [
            {"id": 1, "nombre": "Presionar"},
            {"id": 2, "nombre": "Defender"},
        ]
    }


def test_devuelve_lista_vacia_si_el_club_no_tiene_comportamientos(
    comportamiento_test_client,
):
    client, session_factory, token, _user_id = comportamiento_test_client
    with session_factory() as db:
        db.query(models.Comportamiento).delete()
        db.commit()

    response = client.get(
        "/api/comportamientos",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    assert response.json() == {"comportamientos": []}


def test_rechaza_usuario_sin_club(comportamiento_test_client):
    client, session_factory, token, user_id = comportamiento_test_client
    with session_factory() as db:
        club = db.query(models.Club).filter_by(owner_id=user_id).one()
        db.delete(club)
        db.commit()

    response = client.get(
        "/api/comportamientos",
        headers=auth_headers(token),
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "El usuario autenticado no tiene un club."


def test_requiere_token(comportamiento_test_client):
    client, _session_factory, _token, _user_id = comportamiento_test_client

    response = client.get("/api/comportamientos")

    assert response.status_code == 401


def test_detalle_comportamiento_exito(comportamiento_test_client):
    client, _session_factory, token, _user_id = comportamiento_test_client

    response = client.get(
        "/api/comportamientos/Presionar",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": 1,
        "name": "Presionar",
        "script": "presionar()",
    }


def test_detalle_comportamiento_no_existente(comportamiento_test_client):
    client, _session_factory, token, _user_id = comportamiento_test_client

    response = client.get(
        "/api/comportamientos/NoExiste",
        headers=auth_headers(token),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Comportamiento no existe"


def test_detalle_comportamiento_usuario_no_club(comportamiento_test_client):
    client, session_factory, token, user_id = comportamiento_test_client

    with session_factory() as db:
        club = db.query(models.Club).filter_by(owner_id=user_id).one()
        db.delete(club)
        db.commit()

    response = client.get(
        "/api/comportamientos/Presionar",
        headers=auth_headers(token),
    )

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "El usuario autenticado no tiene un club."
    )

def test_no_puede_acceder_comportamiento_de_otro_club(
    comportamiento_test_client,
):
    client, _session_factory, token, _user_id = comportamiento_test_client

    response = client.get(
        "/api/comportamientos/Privado de otro club",
        headers=auth_headers(token),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Comportamiento no existe"