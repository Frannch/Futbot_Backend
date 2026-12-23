from unittest.mock import MagicMock
import pytest
from fastapi import HTTPException, BackgroundTasks
from app.routers.user import registrar_usuario , login
from app.schemas import UserRegisterRequest , UserLoginRequest
import json
from app.models import Club, User


@pytest.fixture
def mock_db():
    return MagicMock()


@pytest.fixture
def mock_hash_password(mocker):
    return mocker.patch(
        "app.routers.user.hash_password", return_value="hashed_secret_123"
    )



def test_registrar_usuario_exitoso(mock_db, mock_hash_password):
    mock_db.query.return_value.filter.return_value.first.return_value = None

    def mock_refresh(user_obj):
        user_obj.id = 1

    mock_db.refresh.side_effect = mock_refresh

    request_data = UserRegisterRequest(
        username="jugador1",
        email="jugador1@test.com",
        password="password123"
    )

    tareas = BackgroundTasks()
    response = registrar_usuario(user_data=request_data, background_tasks = tareas, db=mock_db)

    assert response.id == 1
    assert response.username == "jugador1"
    assert response.email == "jugador1@test.com"
    assert response.mensaje == "Usuario registrado exitosamente. Revisa tu correo para verificar la cuenta"

    mock_db.add.assert_called_once()
    # uno al crear usuario y otro al guardar la hora del mail
    assert mock_db.commit.call_count == 2
    # quedo programado el mail de verificacion
    assert len(tareas.tasks) == 1


def test_registrar_usuario_error_username_existente(mock_db):
    usuario_existente = MagicMock()
    usuario_existente.username = "jugador1"
    
    mock_db.query.return_value.filter.return_value.first.return_value = usuario_existente

    request_data = UserRegisterRequest(
        username="jugador1",
        email="otro_email@test.com",
        password="password123"
    )

    with pytest.raises(HTTPException) as exc_info:
        registrar_usuario(user_data=request_data, background_tasks = BackgroundTasks(), db=mock_db)

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "El nombre de usuario ya está registrado."
    
    # Nos aseguramos de que NO se intentó guardar nada en la BD
    mock_db.add.assert_not_called()
    mock_db.commit.assert_not_called()


def test_registrar_usuario_error_email_existente(mock_db):
    mock_user = MagicMock()
    mock_db.query.return_value.filter.return_value.first.side_effect = [None, mock_user]

    request_data = UserRegisterRequest(
        username="jugador2",
        email="mismo_email@test.com",
        password="password123"
    )

    with pytest.raises(HTTPException) as exc_info:
        registrar_usuario(user_data=request_data, background_tasks = BackgroundTasks(), db=mock_db)

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "El correo electrónico ya está registrado."
    
    mock_db.add.assert_not_called()

    """TEST DE INICIO DE SESÓN"""

def test_login_exitoso_con_club(mock_db, mocker):
    mock_usuario = MagicMock()
    mock_usuario.username = "jugador1"
    mock_usuario.id = 1
    mock_usuario.hashed_password = "hashed_password_123"

    mock_club = MagicMock()
    mock_club.id = 10
    mock_club.nombre = "Los Halcones FC"
    
    def query_side_effect(model):
        query_mock = MagicMock()
        if model == User:
            query_mock.filter.return_value.first.return_value = mock_usuario
        elif model == Club:
            query_mock.filter.return_value.first.return_value = mock_club
        return query_mock

    mock_db.query.side_effect = query_side_effect

    mocker.patch("app.routers.user.verificar_password", return_value=True)
    mocker.patch("app.routers.user.crear_token_jwt", return_value="fake_jwt_token_123")

    request_data = UserLoginRequest(username="jugador1", password="password123")

    response = login(user_data=request_data, db=mock_db)

    assert response.token == "fake_jwt_token_123"
    assert response.mensaje == "autenticación exitosa"
    assert response.user_id == 1
    assert response.tiene_club == 10

def test_login_exitoso_sin_club(mock_db, mocker):
    """Verifica login exitoso cuando el usuario NO tiene ningún club."""
    mock_usuario = MagicMock()
    mock_usuario.username = "jugador1"
    mock_usuario.id = 1
    mock_usuario.hashed_password = "hashed_password_123"

    # La 1ª consulta (models.User) devuelve el usuario, la 2ª consulta (models.Club) devuelve None
    def query_side_effect(model):
        query_mock = MagicMock()
        if model == User:
            query_mock.filter.return_value.first.return_value = mock_usuario
        elif model == Club:
            query_mock.filter.return_value.first.return_value = None
        return query_mock

    mock_db.query.side_effect = query_side_effect

    mocker.patch("app.routers.user.verificar_password", return_value=True)
    mocker.patch(
        "app.routers.user.crear_token_jwt", return_value="fake_jwt_token_123"
    )

    request_data = UserLoginRequest(username="jugador1", password="password123")

    response = login(user_data=request_data, db=mock_db)

    assert response.token == "fake_jwt_token_123"
    assert response.mensaje == "autenticación exitosa"
    assert response.user_id == 1
    assert response.tiene_club is None


def test_login_campos_vacios(mock_db):
    """ Caso 400 Bad Request: Nombre o contraseña con espacios/vacíos """
    request_data = UserLoginRequest(username="   ", password="")

    response = login(user_data=request_data, db=mock_db)

    assert response.status_code == 400
    
    data = json.loads(response.body)
    assert data["error"] == "Hay campos vacios"


def test_login_usuario_incorrecto(mock_db):
    """ Caso 401 Unauthorized: El usuario no existe en la BD """
    mock_db.query.return_value.filter.return_value.first.return_value = None

    request_data = UserLoginRequest(username="no_existo", password="password123")

    response = login(user_data=request_data, db=mock_db)

    assert response.status_code == 401
    
    data = json.loads(response.body)
    assert data["error"] == "Nombre de usuario o contraseña incorrectos"


def test_login_password_incorrecta(mock_db, mocker):
    """ Caso 401 Unauthorized: El usuario existe pero la contraseña no coincide """
    mock_usuario = MagicMock()
    mock_usuario.username = "jugador1"
    mock_usuario.hashed_password = "hashed_password_123"
    
    mock_db.query.return_value.filter.return_value.first.return_value = mock_usuario

    mocker.patch("app.routers.user.verificar_password", return_value=False)

    request_data = UserLoginRequest(username="jugador1", password="password_incorrecta")

    response = login(user_data=request_data, db=mock_db)

    assert response.status_code == 401
    
    data = json.loads(response.body)
    assert data["error"] == "Nombre de usuario o contraseña incorrectos"