from fastapi.testclient import TestClient
from app.main import app
from app.api.deps import get_user_jwt
from app import models
from app.database import get_db
from unittest.mock import MagicMock

client = TestClient(app)

def test_obtener_perfil_privado_exitoso():
    usuario_mock = models.User(
        id=1,
        username="maximo",
        email="maximo@example.com",
        is_verified=True
    )

    # Sobreescribimos la dependencia real que usa tu endpoint
    app.dependency_overrides[get_user_jwt] = lambda: usuario_mock
    club_mock = models.Club(
        id=10,
        name="Club de Maximo",
        photo="static\\uploads\\escudo.jpg",
        owner_id=1,
    )
    db_mock = MagicMock()
    db_mock.query.return_value.filter.return_value.first.return_value = club_mock
    app.dependency_overrides[get_db] = lambda: db_mock

    try:
        response = client.get("/api/users/1")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == 1
        assert data["username"] == "maximo"
        assert data["email"] == "maximo@example.com"
        assert data["club_photo"] == "/static/uploads/escudo.jpg"
    finally:
        app.dependency_overrides.clear()


def test_obtener_perfil_privado_sin_club_devuelve_foto_nula():
    usuario_mock = models.User(
        id=1,
        username="maximo",
        email="maximo@example.com",
        is_verified=True,
    )
    db_mock = MagicMock()
    db_mock.query.return_value.filter.return_value.first.return_value = None
    app.dependency_overrides[get_user_jwt] = lambda: usuario_mock
    app.dependency_overrides[get_db] = lambda: db_mock

    try:
        response = client.get("/api/users/1")

        assert response.status_code == 200
        assert response.json()["club_photo"] is None
    finally:
        app.dependency_overrides.clear()


def test_obtener_perfil_privado_prohibido_otro_usuario():
    usuario_mock = models.User(
        id=1,
        username="maximo",
        email="maximo@example.com",
        is_verified=True
    )

    app.dependency_overrides[get_user_jwt] = lambda: usuario_mock

    try:
        response = client.get("/api/users/2")

        assert response.status_code == 403
        data = response.json()
        assert data["detail"] == "No tienes permisos para consultar la información privada de este usuario."
    finally:
        app.dependency_overrides.clear()