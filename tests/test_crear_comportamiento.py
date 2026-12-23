from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.models import Club
from app.api.deps import get_user_jwt
from app.crud.comportamientos import DEFAULT_COMPORTAMIENTOS, comportamiento_en_liga_activa, crear_comportamiento
from app.database import Base, get_db
from app.main import app
from motor.ejecutor import ejecutar_script
from motor.seguridad import range_limitado, validar_script

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
Sesion = sessionmaker(bind=engine, autoflush=False, autocommit=False)

SCRIPT = "perseguir_pelota()"


@pytest.fixture
def db():
    Base.metadata.create_all(bind=engine)
    sesion = Sesion()
    yield sesion
    sesion.close()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def usuario(db):
    user = models.User(username="santi", email="santi@mail.com", hashed_password="x", is_verified=True)
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def club(db, usuario):
    club = models.Club(name="Mi Club", photo="x.jpg", owner_id=usuario.id)
    db.add(club)
    db.commit()
    return club


@pytest.fixture
def client(db, usuario):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_user_jwt] = lambda: usuario
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_user_jwt, None)


def test_crear_ok(client, db, club):
    r = client.post("/api/comportamientos", json={"name": "Goleador", "script": "rematar_al_arco()"})
    assert r.status_code == 201
    assert r.json()["name"] == "Goleador"
    comp = db.query(models.Comportamiento).filter_by(club_id=club.id, nombre="Goleador").first()
    assert comp is not None
    assert comp.codigo_python == "rematar_al_arco()"


def test_nombre_repetido(client, db, club):
    crear_comportamiento(db, club.id, "Goleador", SCRIPT)
    r = client.post("/api/comportamientos", json={"name": "Goleador", "script": SCRIPT})
    assert r.status_code == 409


def test_mismo_nombre_otro_club(client, db, club):
    otro = models.User(username="otro", email="otro@mail.com", hashed_password="x")
    db.add(otro)
    db.flush()
    otro_club = models.Club(name="Otro", photo="x.jpg", owner_id=otro.id)
    db.add(otro_club)
    db.commit()
    crear_comportamiento(db, otro_club.id, "Goleador", SCRIPT)

    r = client.post("/api/comportamientos", json={"name": "Goleador", "script": SCRIPT})
    assert r.status_code == 201


def test_sin_club(client):
    r = client.post("/api/comportamientos", json={"name": "Goleador", "script": SCRIPT})
    assert r.status_code == 403


def test_script_invalido(client, db, club):
    r = client.post("/api/comportamientos", json={"name": "Goleador", "script": "import os"})
    assert r.status_code == 400
    assert db.query(models.Comportamiento).filter_by(nombre="Goleador").first() is None


@pytest.mark.parametrize("body", [{}, {"name": "Goleador"}, {"script": SCRIPT}, {"name": "", "script": SCRIPT}])
def test_body_invalido(client, db, club, body):
    r = client.post("/api/comportamientos", json=body)
    assert r.status_code == 422