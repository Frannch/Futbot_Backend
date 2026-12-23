import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.auth.jwt import (
    ALGORITHM,
    SECRET_KEY,
    TIPO_VERIFICACION,
    crear_token_jwt,
    crear_token_verificacion,
)
from app.database import Base, get_db
from app.email import verification
from app.main import app

# base en memoria para no tocar usuarios.db
engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
)
Sesion = sessionmaker(bind=engine, autoflush=False, autocommit=False)


@pytest.fixture
def db():
    Base.metadata.create_all(bind=engine)
    sesion = Sesion()
    yield sesion
    sesion.close()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client(db):
    def db_de_prueba():
        yield db

    app.dependency_overrides[get_db] = db_de_prueba
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def mails(monkeypatch):
    # en vez de mandar el mail, anotamos a quien se iba a mandar
    falso = AsyncMock()
    monkeypatch.setattr(verification, "enviar_correo_verificacion", falso)
    return falso

@pytest.fixture(autouse=True)
def verificacion_prendida(monkeypatch):
    monkeypatch.setattr("app.routers.user.VERIFICACION_EMAIL_ACTIVA", True)

def ahora():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def registrar(client, nombre="santi"):
    r = client.post(
        "/api/auth/registro",
        json={"username": nombre, "email": f"{nombre}@mail.com", "password": "12345678"},
    )
    assert r.status_code == 201
    return r.json()["id"]


def buscar_usuario(db, user_id):
    db.expire_all()   # releer de la base, no lo que quedo en memoria
    return db.get(models.User, user_id)


def verificar(client, token):
    r = client.get(
        "/api/auth/verificar-email", params={"token": token}, follow_redirects=False
    )
    return r.headers["location"]


def login(client, nombre="santi"):
    return client.post(
        "/api/auth/login", json={"username": nombre, "password": "12345678"}
    )


def envejecer_ultimo_envio(db, user_id):
    usuario = buscar_usuario(db, user_id)
    usuario.verification_email_sent_at = ahora() - timedelta(minutes=5)
    db.commit()


# registro

def test_registro_crea_usuario_sin_verificar_y_programa_el_mail(client, db, mails):
    user_id = registrar(client)

    assert buscar_usuario(db, user_id).is_verified is False
    mails.assert_called_once()
    assert mails.call_args.args[0] == "santi@mail.com"


def test_el_correo_lleva_el_enlace_con_el_token(monkeypatch):
    enviados = []

    class FastMailFalso:
        def __init__(self, conf):
            pass

        async def send_message(self, mensaje):
            enviados.append(mensaje)

    monkeypatch.setattr(verification, "FastMail", FastMailFalso)
    asyncio.run(verification.enviar_correo_verificacion("a@mail.com", "TOKEN123"))

    assert "/api/auth/verificar-email?token=TOKEN123" in enviados[0].body


def test_si_falla_el_envio_no_explota(monkeypatch):
    class FastMailRoto:
        def __init__(self, conf):
            pass

        async def send_message(self, mensaje):
            raise ConnectionError("smtp caido")

    monkeypatch.setattr(verification, "FastMail", FastMailRoto)
    # no tiene que lanzar nada, solo loguear
    asyncio.run(verification.enviar_correo_verificacion("a@mail.com", "TOKEN123"))


# verificar email

def test_token_valido_verifica_y_redirige_ok(client, db, mails):
    user_id = registrar(client)

    destino = verificar(client, crear_token_verificacion(user_id))

    assert destino.endswith("/verificacion?estado=ok")
    assert buscar_usuario(db, user_id).is_verified is True


def test_entrar_dos_veces_al_enlace_no_da_error(client, db, mails):
    user_id = registrar(client)
    token = crear_token_verificacion(user_id)

    verificar(client, token)
    destino = verificar(client, token)

    assert destino.endswith("estado=ok")
    assert buscar_usuario(db, user_id).is_verified is True


def test_token_vencido_redirige_expirado(client, db, mails):
    user_id = registrar(client)
    vencido = jwt.encode(
        {
            "tipo": TIPO_VERIFICACION,
            "id_verificar": user_id,
            "exp": datetime.now(timezone.utc) - timedelta(minutes=1),
        },
        SECRET_KEY,
        algorithm=ALGORITHM,
    )

    destino = verificar(client, vencido)

    assert destino.endswith("estado=expirado")
    assert buscar_usuario(db, user_id).is_verified is False


def test_token_modificado_redirige_invalido(client, db, mails):
    user_id = registrar(client)

    destino = verificar(client, crear_token_verificacion(user_id) + "x")

    assert destino.endswith("estado=invalido")
    assert buscar_usuario(db, user_id).is_verified is False


def test_sin_token_redirige_invalido(client, db, mails):
    r = client.get("/api/auth/verificar-email", follow_redirects=False)
    assert r.headers["location"].endswith("estado=invalido")


def test_token_de_login_no_verifica(client, db, mails):
    user_id = registrar(client)
    token_login = crear_token_jwt({"sub": "santi", "user_id": user_id})

    destino = verificar(client, token_login)

    assert destino.endswith("estado=invalido")
    assert buscar_usuario(db, user_id).is_verified is False


def test_token_de_verificacion_no_sirve_para_entrar(client, db, mails):
    user_id = registrar(client)
    token = crear_token_verificacion(user_id)

    r = client.get("/api/jugadores", headers={"Authorization": f"Bearer {token}"})

    assert r.status_code == 401


# reenviar

def test_reenviar_a_cuenta_sin_verificar_manda_mail(client, db, mails):
    user_id = registrar(client)
    envejecer_ultimo_envio(db, user_id)
    mails.reset_mock()

    r = client.post("/api/auth/reenviar-verificacion", json={"email": "santi@mail.com"})

    assert r.status_code == 200
    mails.assert_called_once()
    # el token nuevo sirve
    token_nuevo = mails.call_args.args[1]
    assert verificar(client, token_nuevo).endswith("estado=ok")


def test_reenviar_a_email_inexistente_no_manda_y_responde_igual(client, db, mails):
    user_id = registrar(client)
    envejecer_ultimo_envio(db, user_id)
    mails.reset_mock()

    exitoso = client.post("/api/auth/reenviar-verificacion", json={"email": "santi@mail.com"})
    mails.reset_mock()
    inexistente = client.post("/api/auth/reenviar-verificacion", json={"email": "nadie@mail.com"})

    mails.assert_not_called()
    assert inexistente.status_code == exitoso.status_code
    assert inexistente.json() == exitoso.json()


def test_reenviar_a_cuenta_verificada_no_manda_y_responde_igual(client, db, mails):
    user_id = registrar(client)
    verificar(client, crear_token_verificacion(user_id))
    envejecer_ultimo_envio(db, user_id)
    mails.reset_mock()

    verificada = client.post("/api/auth/reenviar-verificacion", json={"email": "santi@mail.com"})
    inexistente = client.post("/api/auth/reenviar-verificacion", json={"email": "nadie@mail.com"})

    mails.assert_not_called()
    assert verificada.json() == inexistente.json()


def test_dos_reenvios_en_60_segundos_mandan_uno_solo(client, db, mails):
    user_id = registrar(client)
    envejecer_ultimo_envio(db, user_id)
    mails.reset_mock()

    client.post("/api/auth/reenviar-verificacion", json={"email": "santi@mail.com"})
    client.post("/api/auth/reenviar-verificacion", json={"email": "santi@mail.com"})

    assert mails.call_count == 1


def test_recien_registrado_no_puede_reenviar_enseguida(client, db, mails):
    registrar(client)
    mails.reset_mock()

    client.post("/api/auth/reenviar-verificacion", json={"email": "santi@mail.com"})

    mails.assert_not_called()


# login

def test_login_sin_verificar_da_403(client, db, mails):
    registrar(client)

    r = login(client)

    assert r.status_code == 403
    assert "token" not in r.json()


def test_login_verificado_funciona(client, db, mails):
    user_id = registrar(client)
    verificar(client, crear_token_verificacion(user_id))

    r = login(client)

    assert r.status_code == 200
    assert r.json()["token"]


def test_login_con_password_mal_sigue_dando_401_aunque_no_este_verificado(client, db, mails):
    registrar(client)

    r = client.post("/api/auth/login", json={"username": "santi", "password": "otra-clave"})

    assert r.status_code == 401

def test_con_verificacion_apagada_queda_verificado_y_no_manda(client, db, mails, monkeypatch):
    monkeypatch.setattr("app.routers.user.VERIFICACION_EMAIL_ACTIVA", False)

    user_id = registrar(client)

    assert buscar_usuario(db, user_id).is_verified is True
    mails.assert_not_called()
    assert login(client).status_code == 200