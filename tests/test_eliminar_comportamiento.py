from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.api.deps import get_user_jwt
from app.crud.comportamientos import DEFAULT_COMPORTAMIENTOS, comportamiento_en_liga_activa, comportamiento_en_uso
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


def nuevo_comp(db, club, nombre="Delantero"):
    comp = models.Comportamiento(nombre=nombre, codigo_python=SCRIPT, club_id=club.id)
    db.add(comp)
    db.commit()
    return comp


def usar_en_liga(db, club, comp, estado):
    liga = models.Ligas(name="LPF", tipo="publica", duracion_partido=5, cantidad_equipos=4,
                        estado=estado, id_club_creador=club.id)
    db.add(liga)
    db.flush()
    conv = models.Convocatoria(id_club=club.id, id_liga=liga.id, formacion_tactica=1)
    db.add(conv)
    db.flush()
    db.add(models.Detalle_Convocatoria(id_convocatoria=conv.id, id_jugador=1,
                                       id_comportamiento=comp.id, rol="titular"))
    db.commit()


def usar_en_amistoso(db, club, comp):
    ahora = datetime.now(timezone.utc).replace(tzinfo=None)
    sol = models.SolicitudAmistoso(id_club_retador=club.id, id_club_rival=club.id,
                                   estado=models.EstadoSolicitudEnum.PENDIENTE,
                                   fecha_creacion=ahora, fecha_expiracion=ahora + timedelta(minutes=5))
    db.add(sol)
    db.flush()
    conv = models.ConvocatoriaDelAmistoso(solicitud_id=sol.id, id_club=club.id, formacion_tactica=1)
    db.add(conv)
    db.flush()
    db.add(models.ConvocadoAmistoso(convocatoria_id=conv.id, jugador_id=1,
                                    rol=models.RolConvocadoEnum.TITULAR, comportamiento_id=comp.id))
    db.commit()


def test_eliminar_ok(client, db, club):
    comp = nuevo_comp(db, club)
    r = client.delete("/api/comportamientos/Delantero")
    assert r.status_code == 204
    db.expire_all()
    assert db.get(models.Comportamiento, comp.id) is None


def test_no_existe(client, db, club):
    r = client.delete("/api/comportamientos/CristianoRonaldo")
    assert r.status_code == 404


def test_de_otro_club(client, db, club):
    otro = models.User(username="otro", email="otro@mail.com", hashed_password="x")
    db.add(otro)
    db.flush()
    otro_club = models.Club(name="Otro", photo="x.jpg", owner_id=otro.id)
    db.add(otro_club)
    db.commit()
    comp = nuevo_comp(db, otro_club, nombre="CataDiaz")
    r = client.delete("/api/comportamientos/CataDiaz")
    assert r.status_code == 404
    db.expire_all()
    assert db.get(models.Comportamiento, comp.id) is not None


def test_sin_club(client):
    r = client.delete("/api/comportamientos/Delantero")
    assert r.status_code == 403


@pytest.mark.parametrize("estado", ["espera", "iniciada", "finalizada"])
def test_en_uso_en_liga(client, db, club, estado):
    comp = nuevo_comp(db, club)
    usar_en_liga(db, club, comp, estado)
    r = client.delete("/api/comportamientos/Delantero")
    assert r.status_code == 409
    assert "asignado a un jugador" in r.json()["detail"]
    db.expire_all()
    assert db.get(models.Comportamiento, comp.id) is not None


def test_en_uso_en_amistoso(client, db, club):
    comp = nuevo_comp(db, club)
    usar_en_amistoso(db, club, comp)
    r = client.delete("/api/comportamientos/Delantero")
    assert r.status_code == 409


def test_en_uso_crud(db, club):
    usado = nuevo_comp(db, club, nombre="Usado")
    libre = nuevo_comp(db, club, nombre="Libre")
    usar_en_amistoso(db, club, usado)
    assert comportamiento_en_uso(db, usado.id)
    assert not comportamiento_en_uso(db, libre.id)