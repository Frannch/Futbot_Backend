# pytest test_clubs.py -v

import io
import os
import pytest
from unittest.mock import MagicMock, mock_open, patch
from fastapi.testclient import TestClient
from fastapi import status
from app.routers.club import listar_clubes
from app import models
from app.database import get_db
from app.auth.jwt import get_user_jwt
from app.main import app


# =====================================================================
# FIXTURES DE CONFIGURACIÓN
# =====================================================================

@pytest.fixture
def mock_db():
    """Crea un Mock para la sesión de SQLAlchemy (Session)."""
    return MagicMock()


@pytest.fixture
def mock_user():
    """Crea un objeto de usuario simulado retornado por el JWT."""
    user = MagicMock(spec=models.User)
    user.id = 1
    user.username = "testuser"
    return user


@pytest.fixture
def client(mock_db, mock_user):
    """
    Cliente de pruebas de FastAPI sobreescribiendo las dependencias 
    get_db y get_user_jwt por nuestros Mocks.
    """
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_user_jwt] = lambda: mock_user

    with TestClient(app) as test_client:
        yield test_client

    # Limpiar overrides después de cada test
    app.dependency_overrides.clear()


# Helper para generar una imagen JPG simulada en memoria
def create_fake_jpg(size_bytes: int = 500) -> tuple:
    fake_file = io.BytesIO(b"A" * size_bytes)
    return ("photo", ("test.jpg", fake_file, "image/jpeg"))


# =====================================================================
# CASOS DE PRUEBA (TESTS)
# =====================================================================

def test_crear_club_exito(client, mock_db, mock_user):
    """Caso 1: Creación exitosa de un club."""
    # Configurar mock de BD: No existen clubes previos con ese dueño ni con ese nombre
    mock_db.query.return_value.filter.return_value.first.return_value = None

    # Simular la creación de la instancia de Club retornado por la BD tras refrescar
    def mock_refresh(instance):
        instance.id = 10

    mock_db.refresh.side_effect = mock_refresh

    # Parchear la escritura en el sistema de archivos (para no guardar archivos reales)
    with patch("os.makedirs"), \
         patch("builtins.open", mock_open()), \
         patch("shutil.copyfileobj"):
         
        response = client.post(
            "/api/clubes/",
            data={"name": "Club Atletico River Plate"},
            files=[create_fake_jpg(size_bytes=500)]
        )

    assert response.status_code == status.HTTP_201_CREATED
    data = response.json()
    assert data["name"] == "Club Atletico River Plate"
    assert data["id"] == 10
    assert data["owner_id"] == mock_user.id
    assert mock_db.add.called
    assert mock_db.commit.called


def test_crear_club_error_usuario_ya_tiene_club(client, mock_db):
    """Caso 2: Error 403 cuando el usuario ya posee un club."""
    # El primer query (por owner_id) devuelve un club existente
    existing_club = MagicMock(spec=models.Club)
    mock_db.query.return_value.filter.return_value.first.return_value = existing_club

    response = client.post(
        "/api/clubes/",
        data={"name": "Club Nuevo"},
        files=[create_fake_jpg()]
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert "El usuario ya posee un club registrado" in response.json()["detail"]


def test_crear_club_error_nombre_duplicado(client, mock_db):
    """Caso 3: Error 409 cuando el nombre del club ya está ocupado."""
    # El primer query (owner_id) devuelve None, pero el segundo (name) devuelve un club
    mock_db.query.return_value.filter.return_value.first.side_effect = [
        None,                        # Consulta 1: existing_user_club
        MagicMock(spec=models.Club)  # Consulta 2: existing_name
    ]

    response = client.post(
        "/api/clubes/",
        data={"name": "Club Repetido"},
        files=[create_fake_jpg()]
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    assert "ya está en uso" in response.json()["detail"]


def test_crear_club_error_formato_foto_invalido(client, mock_db):
    """Caso 4: Error 400 cuando el archivo enviado no es un 'image/jpeg'."""
    mock_db.query.return_value.filter.return_value.first.return_value = None

    # Archivo enviado con content-type 'image/png'
    fake_png = ("photo", ("test.png", io.BytesIO(b"PNG_DATA"), "image/png"))

    response = client.post(
        "/api/clubes/",
        data={"name": "Club Valido"},
        files=[fake_png]
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "debe ser un archivo de imagen válido (JPG/JPEG)" in response.json()["detail"]


def test_crear_club_error_foto_supera_1mb(client, mock_db):
    """Caso 5: Error 400 cuando el archivo pesa más de 1 MB."""
    mock_db.query.return_value.filter.return_value.first.return_value = None

    # Generar un archivo de 1.5 MB (1.5 * 1024 * 1024 bytes)
    big_file_size = int(1.5 * 1024 * 1024)
    big_jpg = create_fake_jpg(size_bytes=big_file_size)

    response = client.post(
        "/api/clubes/",
        data={"name": "Club Valido"},
        files=[big_jpg]
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "supera el límite permitido de 1 MB" in response.json()["detail"]

def test_crear_club_error_jwt_invalido_o_ausente(mock_db):
    """Caso 6: Error 401 cuando el token JWT es inválido, falso o expirado."""
    app.dependency_overrides[get_db] = lambda: mock_db

    if get_user_jwt in app.dependency_overrides:
        del app.dependency_overrides[get_user_jwt]

    with TestClient(app) as client_unauthorized:
        headers = {"Authorization": "Bearer token_inventado_invalido_12345"}
        
        response = client_unauthorized.post(
            "/api/clubes/",
            headers=headers,
            data={"name": "Club Test"},
            files=[create_fake_jpg()]
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert "detail" in response.json()

        response_no_header = client_unauthorized.post(
            "/api/clubes/",
            data={"name": "Club Test"},
            files=[create_fake_jpg()]
        )

        assert response_no_header.status_code == status.HTTP_401_UNAUTHORIZED

    app.dependency_overrides.clear()
def test_listar_clubes_vacio(mock_db, mock_user):
    mock_db.query.return_value.filter.return_value.all.return_value = []

    resultado = listar_clubes(nombre=None, db=mock_db, current_user=mock_user)

    assert resultado == []
    assert len(resultado) == 0
    mock_db.query.assert_called_once()


def test_listar_clubes_exitoso(mock_db, mock_user):
    club_rival_1 = MagicMock()
    club_rival_1.id = 10
    club_rival_1.name = "Boca Juniors"
    club_rival_1.owner_id = 2

    club_rival_2 = MagicMock()
    club_rival_2.id = 11
    club_rival_2.name = "River Plate"
    club_rival_2.owner_id = 3

    mock_db.query.return_value.filter.return_value.all.return_value = [
        club_rival_1,
        club_rival_2,
    ]

    resultado = listar_clubes(nombre=None, db=mock_db, current_user=mock_user)

    assert len(resultado) == 2
    assert resultado[0].name == "Boca Juniors"
    assert resultado[1].name == "River Plate"
    mock_db.query.assert_called_once()