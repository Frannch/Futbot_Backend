import pytest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app import models
from app.auth.jwt import get_user_jwt
from app.database import Base, get_db

client = TestClient(app)

# ============================================================================
# CONFIGURACIÓN DE BASE DE DATOS SQLITE EN MEMORIA PARA TESTS
# ============================================================================
SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="function")
def db_session():
    """Crea las tablas en una base de datos limpia en memoria para cada test."""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    
    # Inyección de dependencia para que FastAPI use esta BD en los endpoints
    app.dependency_overrides[get_db] = lambda: session
    
    yield session
    
    session.close()
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.pop(get_db, None)


# ============================================================================
# FIXTURES DE CONFIGURACIÓN Y MOCKS DE AUTENTICACIÓN / WEBSOCKET
# ============================================================================

@pytest.fixture
def mock_jwt_user():
    """Simula un usuario autenticado vía JWT."""
    user = models.User(id=1, username="testuser", email="test@example.com")
    app.dependency_overrides[get_user_jwt] = lambda: user
    yield user
    app.dependency_overrides.pop(get_user_jwt, None)


@pytest.fixture
def mock_ws_manager():
    """Mockea el WebSocket manager para evitar conexiones reales."""
    with patch("app.websoket.ws_manager.manager.send_personal_message", new_callable=AsyncMock) as mock_send:
        yield mock_send


@pytest.fixture
def setup_db_data(db_session):
    """
    Crea las entidades básicas necesarias en la BD de pruebas:
    - Club retador (owner_id=1)
    - Club rival (owner_id=2)
    - 6 jugadores para el retador
    - 6 jugadores para el rival
    - 1 comportamiento para el retador
    """
    club_retador = models.Club(id=1, name="Retador FC", photo="photo.png", owner_id=1)
    club_rival = models.Club(id=2, name="Rival FC", photo="photo.png", owner_id=2)
    db_session.add_all([club_retador, club_rival])
    db_session.flush()

    # Jugadores del club retador (IDs 101 al 106)
    jugadores_retador = [
        models.Jugador(id=100 + i, name=f"Retador {i}", speed=80, strength=80, power=80, agility=80, control=80, club_id=club_retador.id)
        for i in range(1, 7)
    ]
    # Jugadores del club rival (IDs 201 al 206)
    jugadores_rival = [
        models.Jugador(id=200 + i, name=f"Rival {i}", speed=80, strength=80, power=80, agility=80, control=80, club_id=club_rival.id)
        for i in range(1, 7)
    ]
    
    # Comportamiento del retador
    comportamiento = models.Comportamiento(id=10, nombre="Ofensivo", codigo_python="pass", club_id=club_retador.id)

    db_session.add_all(jugadores_retador + jugadores_rival + [comportamiento])
    db_session.commit()

    return {
        "club_retador": club_retador,
        "club_rival": club_rival,
        "jugadores_retador": jugadores_retador,
        "jugadores_rival": jugadores_rival,
        "comportamiento": comportamiento,
    }


@pytest.fixture
def valid_payload():
    """Payload válido con 3 titulares y 3 suplentes."""
    return {
        "formacion_tactica": 1,
        "jugadores_convocados": [
            {"id_jugador": 101, "rol": "titular", "comportamiento": "Ofensivo"},
            {"id_jugador": 102, "rol": "titular", "comportamiento": "Ofensivo"},
            {"id_jugador": 103, "rol": "titular", "comportamiento": "Ofensivo"},
            {"id_jugador": 104, "rol": "suplente", "comportamiento": None},
            {"id_jugador": 105, "rol": "suplente", "comportamiento": None},
            {"id_jugador": 106, "rol": "suplente", "comportamiento": None},
        ],
    }


# ============================================================================
# CASOS DE PRUEBA UNITARIOS
# ============================================================================

def test_solicitar_amistoso_exito(mock_jwt_user, setup_db_data, valid_payload, mock_ws_manager, db_session):
    """Prueba el flujo exitoso de creación de solicitud, convocatoria y convocados."""
    response = client.post("/api/clubes/2/amistosos/solicitar", json=valid_payload)

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert "id_solicitud_amistoso" in data
    assert data["mensaje"] == "Notifica al Usuario Retador que la invitación fue enviada exitosamente al rival y confirma el inicio del temporizador de espera"

    # Verificar inserción en DB
    solicitud_db = db_session.query(models.SolicitudAmistoso).get(data["id_solicitud_amistoso"])
    assert solicitud_db is not None
    assert solicitud_db.id_club_retador == 1
    assert solicitud_db.id_club_rival == 2
    assert solicitud_db.estado == models.EstadoSolicitudEnum.PENDIENTE

    # Verificar notificación WebSocket
    mock_ws_manager.assert_called_once()


def test_solicitar_amistoso_sin_club_retador(mock_jwt_user, setup_db_data, valid_payload):
    """Error 400 si el usuario autenticado no posee un club."""
    app.dependency_overrides[get_user_jwt] = lambda: models.User(id=999, username="sinclub", email="sinclub@example.com")
    
    response = client.post("/api/clubes/2/amistosos/solicitar", json=valid_payload)
    
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["detail"] == "El usuario autenticado no posee un club registrado."


def test_solicitar_amistoso_club_rival_inexistente(mock_jwt_user, setup_db_data, valid_payload):
    """Error 404 si el club rival no existe en la BD."""
    response = client.post("/api/clubes/9999/amistosos/solicitar", json=valid_payload)

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()["detail"]["error"] == "El club rival seleccionado ya no existe o no fue encontrado en la base de datos"


def test_solicitar_amistoso_rival_jugadores_insuficientes(mock_jwt_user, setup_db_data, valid_payload, db_session):
    """Error 400 si el club rival posee menos de 6 jugadores."""
    # Eliminar jugadores del rival para dejar solo 3
    db_session.query(models.Jugador).filter(models.Jugador.club_id == 2).delete()
    for i in range(1, 4):
        db_session.add(models.Jugador(id=300 + i, name=f"P{i}", speed=50, strength=50, power=50, agility=50, control=50, club_id=2))
    db_session.commit()

    response = client.post("/api/clubes/2/amistosos/solicitar", json=valid_payload)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["detail"] == "El club rival no cumple con los requisitos mínimos de convocatoria"


def test_solicitar_amistoso_cantidad_convocados_distinta_de_6(mock_jwt_user, setup_db_data, valid_payload):
    """Error 400 si se envían más o menos de 6 jugadores."""
    payload_invalido = valid_payload.copy()
    payload_invalido["jugadores_convocados"] = payload_invalido["jugadores_convocados"][:5]  # Solo 5 jugadores

    response = client.post("/api/clubes/2/amistosos/solicitar", json=payload_invalido)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "No cumple con los requisitos mínimos de convocatoria" in response.json()["detail"]["error"]


def test_solicitar_amistoso_titular_sin_comportamiento(mock_jwt_user, setup_db_data, valid_payload):
    """Error 400 si un jugador titular viene con comportamiento None."""
    payload_invalido = valid_payload.copy()
    payload_invalido["jugadores_convocados"][0]["comportamiento"] = None

    response = client.post("/api/clubes/2/amistosos/solicitar", json=payload_invalido)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "No cumple con los requisitos mínimos de convocatoria" in response.json()["detail"]["error"]


def test_solicitar_amistoso_suplente_con_comportamiento(mock_jwt_user, setup_db_data, valid_payload):
    """Error 400 si un jugador suplente incluye un comportamiento."""
    payload_invalido = valid_payload.copy()
    payload_invalido["jugadores_convocados"][3]["comportamiento"] = "Ofensivo"

    response = client.post("/api/clubes/2/amistosos/solicitar", json=payload_invalido)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "No cumple con los requisitos mínimos de convocatoria" in response.json()["detail"]["error"]


def test_solicitar_amistoso_distribucion_titulares_suplentes_invalida(mock_jwt_user, setup_db_data, valid_payload):
    """Error 400 si no hay exactamente 3 titulares y 3 suplentes."""
    payload_invalido = valid_payload.copy()
    payload_invalido["jugadores_convocados"][3]["rol"] = "titular"
    payload_invalido["jugadores_convocados"][3]["comportamiento"] = "Ofensivo"

    response = client.post("/api/clubes/2/amistosos/solicitar", json=payload_invalido)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["detail"]["error"] == "No cumple con los requisitos mínimos de convocatoria, faltan titulares o suplentes"


def test_solicitar_amistoso_jugadores_duplicados(mock_jwt_user, setup_db_data, valid_payload):
    """Error 400 si se repite el id_jugador en la lista."""
    payload_invalido = valid_payload.copy()
    payload_invalido["jugadores_convocados"][1]["id_jugador"] = 101  # ID 101 repetido

    response = client.post("/api/clubes/2/amistosos/solicitar", json=payload_invalido)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["detail"]["error"] == "Se enviaron jugadores duplicados."


def test_solicitar_amistoso_jugadores_no_pertenecen_al_retador(mock_jwt_user, setup_db_data, valid_payload):
    """Error 400 si uno o más jugadores pertenecen a otro club (o no existen)."""
    payload_invalido = valid_payload.copy()
    payload_invalido["jugadores_convocados"][0]["id_jugador"] = 201  # Pertenece al rival (id_club = 2)

    response = client.post("/api/clubes/2/amistosos/solicitar", json=payload_invalido)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "No cumple con los requisitos mínimos de convocatoria" in response.json()["detail"]["error"]


def test_solicitar_amistoso_comportamiento_inexistente(mock_jwt_user, setup_db_data, valid_payload):
    """Error 400 si el comportamiento indicado no existe o no es del club retador."""
    payload_invalido = valid_payload.copy()
    payload_invalido["jugadores_convocados"][0]["comportamiento"] = "Inexistente"

    response = client.post("/api/clubes/2/amistosos/solicitar", json=payload_invalido)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["detail"]["error"] == "El comportamiento 'Inexistente' no existe o no pertenece a tu club."


def test_solicitar_amistoso_error_servidor_y_rollback(mock_jwt_user, setup_db_data, valid_payload, db_session):
    """Prueba el manejo de excepciones imprevistas y el rollback de la BD."""
    with patch.object(db_session, "add", side_effect=Exception("Fallo simulación DB")):
        response = client.post("/api/clubes/2/amistosos/solicitar", json=valid_payload)

        assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert response.json()["detail"] == "Error inesperado"
