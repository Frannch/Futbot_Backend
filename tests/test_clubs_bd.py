import io
import pytest
from unittest.mock import MagicMock, mock_open, patch
from fastapi import status
from fastapi.testclient import TestClient

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

from app import models , schemas
from app.main import app
from app.database import Base, get_db
from app.auth.jwt import get_user_jwt 

SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"

test_engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool
)

TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

@pytest.fixture(scope="function")
def db_session():
    """
    Simula la recreación de tablas que haces en main.py:
    Base.metadata.drop_all / create_all
    """
    Base.metadata.create_all(bind=test_engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=test_engine)

@pytest.fixture(scope="function")
def test_user(db_session: Session):
    """
    Inserta un usuario real en la base de datos de prueba para que 
    el club tenga un 'owner_id' válido por clave foránea.
    """
    user = models.User(
        username="usuario_persistencia",
        email="test_persistencia@example.com",
        hashed_password="hashed_secret_123" 
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture(scope="function")
def client(db_session: Session, test_user: models.User):
    """
    Inyecta la sesión de la BD en memoria y el usuario autenticado
    usando dependency_overrides.
    """
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_user_jwt] = lambda: test_user

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


# Helper para generar foto simulada
def crear_foto_jpg_mock():
    fake_file = io.BytesIO(b"DATA_DE_IMAGEN_JPG")
    return ("photo", ("foto_club.jpg", fake_file, "image/jpeg"))


# =====================================================================
# Test de peristencia
# =====================================================================

def test_crear_club_persistencia(client, db_session: Session, test_user: models.User):
    """
    Paso 1: Realiza el POST HTTP.
    Paso 2: Realiza una consulta SELECT directa sobre la tabla 'clubs' 
            para comprobar que el registro quedó guardado físicamente.
    """
    nombre_club = "Club Persistencia SQLite"

    with patch("os.makedirs"), patch("builtins.open", mock_open()), patch("shutil.copyfileobj"):
        response = client.post(
            "/api/clubes/",
            data={"name": nombre_club},
            files=[crear_foto_jpg_mock()]
        )

    assert response.status_code == status.HTTP_201_CREATED

    club_guardado = db_session.query(models.Club).filter(models.Club.name == nombre_club).first()

    assert club_guardado is not None, "El registro no se encontró en la base de datos"
    assert club_guardado.id is not None
    assert club_guardado.name == nombre_club
    assert club_guardado.owner_id == test_user.id
    assert "static/uploads/" in club_guardado.photo

    comportamientos = (
        db_session.query(models.Comportamiento)
        .filter(models.Comportamiento.club_id == club_guardado.id)
        .all()
    )
    assert {comportamiento.nombre for comportamiento in comportamientos} == {
        "Mediocampista 5",
        "Delantero 9",
        "Defensor",
    }