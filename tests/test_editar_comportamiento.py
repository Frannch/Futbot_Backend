from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.api.deps import get_user_jwt
from app.crud.comportamientos import DEFAULT_COMPORTAMIENTOS, comportamiento_en_liga_activa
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


def crear_comp(db, club, nombre="Delantero"):
    comp = models.Comportamiento(nombre=nombre, codigo_python=SCRIPT, club_id=club.id)
    db.add(comp)
    db.commit()
    return comp


def usar_en_liga(db, club, comp, estado):
    liga = models.Ligas(name="Liga", tipo="publica", duracion_partido=5, cantidad_equipos=4,
                        estado=estado, id_club_creador=club.id)
    db.add(liga)
    db.flush()
    conv = models.Convocatoria(id_club=club.id, id_liga=liga.id, formacion_tactica=1)
    db.add(conv)
    db.flush()
    db.add(models.Detalle_Convocatoria(id_convocatoria=conv.id, id_jugador=1,
                                       id_comportamiento=comp.id, rol="titular"))
    db.commit()


def recargar(db, comp):
    db.expire_all()
    return db.get(models.Comportamiento, comp.id)


def test_editar_ok(client, db, club):
    comp = crear_comp(db, club)
    r = client.put("/api/comportamientos/Delantero", json={"name": "Goleador", "script": "rematar_al_arco()"})
    assert r.status_code == 200
    assert r.json()["name"] == "Goleador"
    assert recargar(db, comp).codigo_python == "rematar_al_arco()"


def test_solo_nombre(client, db, club):
    comp = crear_comp(db, club)
    r = client.put("/api/comportamientos/Delantero", json={"name": "Goleador"})
    assert r.status_code == 200
    assert recargar(db, comp).codigo_python == SCRIPT


def test_mismo_nombre(client, db, club):
    crear_comp(db, club)
    r = client.put("/api/comportamientos/Delantero", json={"name": "Delantero"})
    assert r.status_code == 200


def test_404(client, db, club):
    otro = models.User(username="otro", email="otro@mail.com", hashed_password="x")
    db.add(otro)
    db.flush()
    otro_club = models.Club(name="Otro", photo="x.jpg", owner_id=otro.id)
    db.add(otro_club)
    db.commit()
    crear_comp(db, otro_club, nombre="Ajeno")

    assert client.put("/api/comportamientos/Fantasma", json={"script": SCRIPT}).status_code == 404
    # el de otro club tampoco lo encuentra
    assert client.put("/api/comportamientos/Ajeno", json={"script": SCRIPT}).status_code == 404


def test_sin_club(client):
    r = client.put("/api/comportamientos/Delantero", json={"script": SCRIPT})
    assert r.status_code == 403


@pytest.mark.parametrize("estado", ["espera", "iniciada"])
def test_en_liga_activa(client, db, club, estado):
    comp = crear_comp(db, club)
    usar_en_liga(db, club, comp, estado)
    r = client.put("/api/comportamientos/Delantero", json={"script": "rematar_al_arco()"})
    assert r.status_code == 409
    assert recargar(db, comp).codigo_python == SCRIPT


def test_liga_finalizada(client, db, club):
    comp = crear_comp(db, club)
    usar_en_liga(db, club, comp, "finalizada")
    r = client.put("/api/comportamientos/Delantero", json={"script": "rematar_al_arco()"})
    assert r.status_code == 200


def test_en_amistoso(client, db, club):
    # los amistosos no bloquean
    comp = crear_comp(db, club)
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

    r = client.put("/api/comportamientos/Delantero", json={"script": "rematar_al_arco()"})
    assert r.status_code == 200


def test_en_liga_activa_crud(db, club):
    usado = crear_comp(db, club, nombre="Usado")
    libre = crear_comp(db, club, nombre="Libre")
    usar_en_liga(db, club, usado, "iniciada")
    assert comportamiento_en_liga_activa(db, usado.id)
    assert not comportamiento_en_liga_activa(db, libre.id)


def test_nombre_repetido(client, db, club):
    crear_comp(db, club, nombre="Delantero")
    crear_comp(db, club, nombre="Defensor")
    r = client.put("/api/comportamientos/Delantero", json={"name": "Defensor"})
    assert r.status_code == 409


def test_script_invalido(client, db, club):
    comp = crear_comp(db, club)
    r = client.put("/api/comportamientos/Delantero", json={"name": "Goleador", "script": "def ("})
    assert r.status_code == 400
    comp = recargar(db, comp)
    assert comp.nombre == "Delantero"
    assert comp.codigo_python == SCRIPT


def test_body_vacio(client, db, club):
    crear_comp(db, club)
    r = client.put("/api/comportamientos/Delantero", json={})
    assert r.status_code == 422


@pytest.mark.parametrize("script", [
    "import os",
    "open('/etc/passwd')",
    "().__class__.__bases__[0].__subclasses__()",
    "while True:\n    pass",
    "x = [0] * 10**8",
])
def test_script_peligroso(client, db, club, script):
    comp = crear_comp(db, club)
    r = client.put("/api/comportamientos/Delantero", json={"script": script})
    assert r.status_code == 400
    assert recargar(db, comp).codigo_python == SCRIPT


def test_defaults_validos():
    for _, codigo in DEFAULT_COMPORTAMIENTOS:
        assert validar_script(codigo) is None


def test_range_limitado():
    assert len(range_limitado(500)) == 500
    with pytest.raises(ValueError):
        range_limitado(1001)


def test_motor():
    assert ejecutar_script("correr(1, 2, 3)", {}) == ("correr", 1, 2, 3)
    # si algo se cuela igual no corre
    assert ejecutar_script("import os\ncorrer(1, 1, 1)", {}) is None
    assert ejecutar_script("open('/etc/passwd')\ncorrer(1, 1, 1)", {}) is None