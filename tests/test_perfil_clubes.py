import pytest
from unittest.mock import MagicMock
from fastapi.testclient import TestClient
from fastapi import HTTPException,status

from app.main import app 
from app.database import get_db
from app.auth.jwt import get_user_jwt
from app import models

mock_user = models.User(id=1, username="testuser", email="test@test.com")

@pytest.fixture
def mock_db():
    return MagicMock()

@pytest.fixture
def client(mock_db):
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_user_jwt] = lambda: mock_user
    
    with TestClient(app) as c:
        yield c
        
    app.dependency_overrides.clear()

def test_obtener_perfil_club_exito(client, mock_db):
    club_del_usuario = models.Club(id=10, name="Mi Club", owner_id=1, photo="mi_foto.jpg")
    club_buscado = models.Club(id=99, name="Club Rival", owner_id=2, photo="rival_foto.jpg")
    
    mock_db.query.return_value.filter.return_value.first.side_effect = [
        club_del_usuario, 
        club_buscado
    ]
    
    response = client.get("/api/clubes/99")
    
    assert response.status_code == 200
    assert response.json()["id"] == 99
    assert response.json()["nombre_club"] == "Club Rival"
    assert response.json()["avatar_url"] == "rival_foto.jpg"

def test_obtener_perfil_club_sin_club_propio_da_403(client, mock_db):
    mock_db.query.return_value.filter.return_value.first.side_effect = [None]
    
    response = client.get("/api/clubes/99")
    
    assert response.status_code == 403
    assert response.json()["detail"] == "Se permite esta funcion si usted posee un club"

def test_obtener_perfil_club_no_existe_da_404(client, mock_db):
    club_del_usuario = models.Club(id=10, name="Mi Club", owner_id=1, photo="mi_foto.jpg")
    
    mock_db.query.return_value.filter.return_value.first.side_effect = [
        club_del_usuario, 
        None
    ]

    response = client.get("/api/clubes/9999")
    
    assert response.status_code == 404
    assert response.json()["detail"] == "Club no encontrado"

def test_obtener_perfil_club_token_invalido_da_401(client):
    def override_get_user_jwt_invalid():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials"
        )

    app.dependency_overrides[get_user_jwt] = override_get_user_jwt_invalid

    response = client.get("/api/clubes/99")

    assert response.status_code == 401