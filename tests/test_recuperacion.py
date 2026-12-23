from unittest.mock import MagicMock, patch
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import models
from app.database import get_db
from app.auth.jwt import crear_token_recuperacion
from app.main import app

client = TestClient(app)

@pytest.fixture
def mock_db_session():
    db = MagicMock(spec=Session)
    app.dependency_overrides[get_db] = lambda: db
    yield db
    app.dependency_overrides.clear()


def test_forgot_password_correo_existente(mock_db_session):
    email_test = "test_recuperacion@futbot.com"
    usuario_mock = models.User(
        id=1,
        username="user_recup",
        email=email_test,
        hashed_password="fake_hashed_password",
        is_verified=True
    )
    
    mock_db_session.query.return_value.filter.return_value.first.return_value = usuario_mock

    with patch("app.email.recuperacion.FastMail.send_message") as mock_send:
        mock_send.return_value = None
        
        response = client.post(
            "/api/auth/forgot-password",
            json={"email": email_test}
        )

    assert response.status_code == 200
    data = response.json()
    assert data["mensaje"] == "Si el correo está registrado, recibirás un enlace para restablecer tu contraseña"


def test_forgot_password_correo_inexistente(mock_db_session):
    mock_db_session.query.return_value.filter.return_value.first.return_value = None

    response = client.post(
        "/api/auth/forgot-password",
        json={"email": "no_existo@futbot.com"}
    )

    assert response.status_code == 200
    data = response.json()
    assert data["mensaje"] == "Si el correo está registrado, recibirás un enlace para restablecer tu contraseña"


def test_forgot_password_email_invalido():
    response = client.post(
        "/api/auth/forgot-password",
        json={"email": "esto-no-es-un-email"}
    )

    assert response.status_code in [400, 422]


def test_reset_password_exitoso(mock_db_session):
    usuario_mock = models.User(
        id=1,
        username="user_reset",
        email="reset@futbot.com",
        hashed_password="old_hashed_password",
        is_verified=True
    )
    mock_db_session.query.return_value.filter.return_value.first.return_value = usuario_mock

    token = crear_token_recuperacion(usuario_mock.id)

    response = client.post(
        "/api/auth/reset-password",
        json={
            "token": token,
            "new_password": "nueva_password_segura"
        }
    )

    assert response.status_code == 200
    assert response.json()["mensaje"] == "Contraseña actualizada exitosamente."
    
    mock_db_session.commit.assert_called_once()


def test_reset_password_token_invalido():
    response = client.post(
        "/api/auth/reset-password",
        json={
            "token": "token_falso_o_mal_formado",
            "new_password": "otra_password"
        }
    )

    assert response.status_code == 400