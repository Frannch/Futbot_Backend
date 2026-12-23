import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock
from app.main import app
from app import models
from app.api.deps import get_user_jwt
from app.database import get_db
from app.auth.jwt import crear_token_cambios_perfil

client = TestClient(app)

@pytest.fixture
def mock_db():
    return MagicMock()

@pytest.fixture
def mock_user():
    user = models.User(
        id=1,
        username="maxi",
        email="maxi@test.com",
        hashed_password="fake_hashed_password"
    )
    return user

def test_actualizar_perfil_exitoso_mail_viejo(mock_db, mock_user):
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_user_jwt] = lambda: mock_user

    mock_db.query.return_value.filter.return_value.first.return_value = None

    with patch("app.routers.perfil.enviar_correo_cambios") as mock_enviar_correo:
        response = client.patch(
            "/api/users/1",
            json={"password": "nueva_password123"}
        )

        assert response.status_code == 200
        mock_enviar_correo.assert_called_once()
        args = mock_enviar_correo.call_args[0]
        assert args[0] == "maxi@test.com"

    app.dependency_overrides.clear()


def test_actualizar_perfil_exitoso_mail_nuevo(mock_db, mock_user):
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_user_jwt] = lambda: mock_user

    mock_db.query.return_value.filter.return_value.first.return_value = None

    with patch("app.routers.perfil.enviar_correo_cambios") as mock_enviar_correo:
        response = client.patch(
            "/api/users/1",
            json={"email": "nuevo_maxi@test.com"}
        )

        assert response.status_code == 200
        mock_enviar_correo.assert_called_once()
        args = mock_enviar_correo.call_args[0]
        assert args[0] == "nuevo_maxi@test.com"

    app.dependency_overrides.clear()


def test_actualizar_perfil_prohibido_403(mock_db, mock_user):
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_user_jwt] = lambda: mock_user

    response = client.patch(
        "/api/users/99",
        json={"username": "hacker"}
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "No tienes permisos para modificar el perfil de otro usuario."

    app.dependency_overrides.clear()


def test_actualizar_perfil_conflicto_409(mock_db, mock_user):
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_user_jwt] = lambda: mock_user

    usuario_existente = models.User(id=2, username="otro_usuario", email="otro@test.com", hashed_password="x")
    mock_db.query.return_value.filter.return_value.first.return_value = usuario_existente

    response = client.patch(
        "/api/users/1",
        json={"username": "otro_usuario"}
    )

    assert response.status_code == 409
    assert "registrado" in response.json()["detail"].lower()

    app.dependency_overrides.clear()


def test_actualizar_perfil_error_validacion_password_422(mock_db, mock_user):
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_user_jwt] = lambda: mock_user

    response = client.patch(
        "/api/users/1",
        json={"password": "123"}
    )

    assert response.status_code == 422

    app.dependency_overrides.clear()

def test_confirmar_cambios_exitoso(mock_db, mock_user):
    app.dependency_overrides[get_db] = lambda: mock_db

    mock_db.query.return_value.filter.return_value.first.return_value = mock_user

    with patch("app.routers.perfil.decodificar_token_cambios_perfil") as mock_decodificar:
        mock_decodificar.return_value = ("ok", 1, {"username": "maxi_actualizado"})

        response = client.get("/api/users/confirmar-cambios?token=token_falso_valido", follow_redirects=False)

        assert response.status_code in (200, 302, 307)
        assert mock_user.username == "maxi_actualizado"
        mock_db.commit.assert_called_once()

    app.dependency_overrides.clear()


def test_confirmar_cambios_con_token_real(mock_db, mock_user):
    # sin mockear el decode, asi se prueba el token de verdad
    app.dependency_overrides[get_db] = lambda: mock_db
    mock_db.query.return_value.filter.return_value.first.return_value = mock_user

    token = crear_token_cambios_perfil(1, {"username": "maxi_actualizado"})
    response = client.get(f"/api/users/confirmar-cambios?token={token}", follow_redirects=False)

    assert response.status_code == 307
    assert mock_user.username == "maxi_actualizado"

    app.dependency_overrides.clear()


def test_confirmar_cambios_token_invalido(mock_db):
    app.dependency_overrides[get_db] = lambda: mock_db

    response = client.get("/api/users/confirmar-cambios?token=cualquiera", follow_redirects=False)

    assert response.status_code == 307
    assert response.headers["location"].endswith("actualizacion=invalido")

    app.dependency_overrides.clear()