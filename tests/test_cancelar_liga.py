from unittest.mock import MagicMock, AsyncMock, patch
import pytest
from fastapi.testclient import TestClient
from fastapi import status

from app.main import app
from app.database import get_db
from app.auth.jwt import get_user_jwt
from app import models

@pytest.fixture
def mock_db():
    """Mock de la sesión de SQLAlchemy (db)."""
    return MagicMock()

@pytest.fixture
def mock_user():
    """Mock del usuario autenticado por JWT."""
    user = MagicMock(spec=models.User)
    user.id = 1
    return user

@pytest.fixture
def client(mock_db, mock_user):
    """Cliente de pruebas inyectando los mocks de DB y JWT."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_user_jwt] = lambda: mock_user
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@patch("app.routers.liga.emitir_liga_no_disponible", new_callable=AsyncMock)
@patch("app.routers.liga.obtener_convocatorias_por_id_liga")
@patch("app.routers.liga.get_league_by_id")
@patch("app.routers.liga.get_club_by_owner")
def test_cancelar_liga_exitoso(
    mock_get_club, mock_get_league, mock_get_convocatorias, mock_emitir, client, mock_db
):
    """Caso 1: Éxito al eliminar una liga en estado 'espera' por su creador."""
    # Arrange
    mock_club = MagicMock()
    mock_club.id = 10
    mock_get_club.return_value = mock_club

    mock_liga = MagicMock()
    mock_liga.id = 5
    mock_liga.id_club_creador = 10
    mock_liga.estado = "espera"
    mock_get_league.return_value = mock_liga

    mock_convocatoria = MagicMock()
    mock_get_convocatorias.return_value = [mock_convocatoria]

    # Act
    response = client.delete("/api/ligas/5")

    # Assert
    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {"message": "Liga eliminada correctamente", "id_liga": 5}
    
    # Verificar interacciones con la base de datos mockeada
    mock_db.delete.assert_any_call(mock_convocatoria)
    mock_db.delete.assert_any_call(mock_liga)
    mock_db.commit.assert_called_once()
    mock_emitir.assert_awaited_once_with(5, "eliminada")


@patch("app.routers.liga.get_club_by_owner")
def test_cancelar_liga_usuario_sin_club(mock_get_club, client, mock_db):
    """Caso 2: El usuario autenticado no tiene un club registrado (404)."""
    mock_get_club.return_value = None

    response = client.delete("/api/ligas/5")

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()["detail"] == "El usuario autenticado no posee ningún club registrado."
    mock_db.commit.assert_not_called()


@patch("app.routers.liga.get_league_by_id")
@patch("app.routers.liga.get_club_by_owner")
def test_cancelar_liga_no_encontrada(mock_get_club, mock_get_league, client, mock_db):
    """Caso 3: La liga solicitada no existe en la base de datos (404)."""
    mock_club = MagicMock()
    mock_club.id = 10
    mock_get_club.return_value = mock_club
    mock_get_league.return_value = None

    response = client.delete("/api/ligas/999")

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()["detail"] == "La liga especificada no existe."
    mock_db.commit.assert_not_called()


@patch("app.routers.liga.get_league_by_id")
@patch("app.routers.liga.get_club_by_owner")
def test_cancelar_liga_sin_permisos(mock_get_club, mock_get_league, client, mock_db):
    """Caso 4: Un usuario intenta eliminar una liga de la cual no es creador (403)."""
    mock_club = MagicMock()
    mock_club.id = 10  # ID del club del usuario actual
    mock_get_club.return_value = mock_club

    mock_liga = MagicMock()
    mock_liga.id_club_creador = 99  # Creador diferente
    mock_get_league.return_value = mock_liga

    response = client.delete("/api/ligas/5")

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert response.json()["detail"] == "No tienes permisos para cancelar o eliminar esta liga."
    mock_db.commit.assert_not_called()


@patch("app.routers.liga.get_league_by_id")
@patch("app.routers.liga.get_club_by_owner")
def test_cancelar_liga_estado_invalido(mock_get_club, mock_get_league, client, mock_db):
    """Caso 5: Se intenta eliminar una liga que ya comenzó o finalizó (400)."""
    mock_club = MagicMock()
    mock_club.id = 10
    mock_get_club.return_value = mock_club

    mock_liga = MagicMock()
    mock_liga.id_club_creador = 10
    mock_liga.estado = "iniciada"  # Estado no permitido para borrar
    mock_get_league.return_value = mock_liga

    response = client.delete("/api/ligas/5")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["detail"] == "No se puede cancelar una liga que ya ha comenzado o finalizado."
    mock_db.commit.assert_not_called()