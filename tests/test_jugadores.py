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
from app.routers.jugadores import router as jugadores_router


@pytest.fixture
def jugador_test_client() -> Generator[tuple[TestClient, sessionmaker[Session], str, int, int], None, None]:
    # Base SQLite aislada en memoria: los tests no tocan usuarios.db.
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )
    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as db:
        user = models.User(
            username="owner_test",
            email="owner_test@example.com",
            hashed_password="hash-de-prueba",
        )
        db.add(user)
        db.commit()
        db.refresh(user)

        club = models.Club(
            name="Club de prueba",
            photo="club-test.jpg",
            owner_id=user.id,
        )
        db.add(club)
        db.commit()
        db.refresh(club)

        user_id = user.id
        club_id = club.id

    def override_get_db() -> Generator[Session, None, None]:
        with TestingSessionLocal() as db:
            yield db

    app = FastAPI()
    app.include_router(jugadores_router)
    app.dependency_overrides[get_db] = override_get_db

    token = crear_token_jwt({"sub": "owner_test", "user_id": user_id})
    with TestClient(app) as client:
        yield client, TestingSessionLocal, token, user_id, club_id

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def datos_jugador(name: str = "ale") -> dict[str, str | int]:
    return {
        "name": name,
        "speed": 60,
        "strength": 60,
        "power": 60,
        "agility": 60,
        "control": 60,
    }


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_crea_jugador_en_el_club_del_usuario(jugador_test_client):
    client, session_factory, token, _user_id, club_id = jugador_test_client

    response = client.post(
        "/api/jugadores",
        json=datos_jugador(),
        headers=auth_headers(token),
    )

    assert response.status_code == 201
    assert response.json()["name"] == "ale"
    assert response.json()["created"] is True

    with session_factory() as db:
        jugador = db.query(models.Jugador).filter_by(name="ale").one()
        assert jugador.club_id == club_id


def test_rechaza_nombre_duplicado_en_el_mismo_club(jugador_test_client):
    client, _session_factory, token, _user_id, _club_id = jugador_test_client
    headers = auth_headers(token)

    primera_respuesta = client.post(
        "/api/jugadores", json=datos_jugador(), headers=headers
    )
    segunda_respuesta = client.post(
        "/api/jugadores", json=datos_jugador(), headers=headers
    )

    assert primera_respuesta.status_code == 201
    assert segunda_respuesta.status_code == 409


def test_rechaza_stats_que_no_suman_300(jugador_test_client):
    client, _session_factory, token, _user_id, _club_id = jugador_test_client
    body = datos_jugador()
    body["speed"] = 50  # El total queda en 290.

    response = client.post(
        "/api/jugadores",
        json=body,
        headers=auth_headers(token),
    )

    assert response.status_code == 400
    assert "suman 290" in response.json()["detail"]


def test_requiere_token(jugador_test_client):
    client, _session_factory, _token, _user_id, _club_id = jugador_test_client

    response = client.post("/api/jugadores", json=datos_jugador())

    assert response.status_code == 401


def test_requiere_que_el_usuario_tenga_club(jugador_test_client):
    client, session_factory, token, _user_id, club_id = jugador_test_client
    with session_factory() as db:
        club = db.query(models.Club).filter_by(id=club_id).one()
        db.delete(club)
        db.commit()

    response = client.post(
        "/api/jugadores",
        json=datos_jugador(),
        headers=auth_headers(token),
    )

    assert response.status_code == 403
