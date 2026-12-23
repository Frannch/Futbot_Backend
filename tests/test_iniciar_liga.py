import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock
from app.main import app
from app.auth.jwt import get_user_jwt
from app.database import get_db
from app.models import Ligas, Club, Convocatoria, User

client = TestClient(app)

# --- Dependencias Simuladas ---
def generar_db_mock(equipos_inscriptos=4):
    """Genera un mock de base de datos especificando cuántos equipos devuelve la consulta."""
    db_mock = MagicMock()
    query_mock = MagicMock()
    filter_mock = MagicMock()
    db_mock.query.return_value = query_mock
    query_mock.filter.return_value = filter_mock
    # Devuelve una lista de tuplas simulando los IDs de los clubes inscriptos
    filter_mock.all.return_value = [(i,) for i in range(1, equipos_inscriptos + 1)]
    return db_mock

def override_get_user_jwt():
    return User(id=1, username="testuser", email="test@test.com")

@pytest.fixture(autouse=True)
def aislar_dependencias():
    # Setup: Se ejecuta ANTES de cada test inyectando los mocks por defecto
    app.dependency_overrides[get_user_jwt] = override_get_user_jwt
    app.dependency_overrides[get_db] = lambda: generar_db_mock(equipos_inscriptos=4)
    yield
    # Teardown: Se ejecuta DESPUÉS de cada test limpiando el estado
    app.dependency_overrides.clear()


# --- Casos de Prueba ---

@patch("app.routers.liga.emitir_inicio_liga")
@patch("app.routers.liga.programar_ejecucion_liga")
@patch("app.routers.liga.crear_fixture_liga")
@patch("app.routers.liga.get_convocatoria_by_id")
@patch("app.routers.liga.get_club_by_owner")
@patch("app.routers.liga.get_league_by_id")
def test_iniciar_liga_exito(
    mock_get_league, 
    mock_get_club, 
    mock_get_convocatoria, 
    mock_crear_fixture, 
    mock_programar,
    mock_emitir
):
    mock_liga = Ligas(id=1, estado="espera", id_club_creador=1, cantidad_equipos=10)
    mock_get_league.return_value = mock_liga
    mock_get_club.return_value = Club(id=1, owner_id=1)
    mock_get_convocatoria.return_value = Convocatoria(id=1, id_club=1, id_liga=1)

    response = client.put("/api/ligas/1/iniciar")

    assert response.status_code == 200
    assert response.json() == {"mensaje": "Liga iniciada correctamente", "id_liga": 1}
    assert mock_liga.estado == "iniciada"
    mock_crear_fixture.assert_called_once()
    mock_programar.assert_called_once_with(1)
    mock_emitir.assert_called_once_with(1)

@patch("app.routers.liga.get_league_by_id")
def test_iniciar_liga_no_existe(mock_get_league):
    mock_get_league.return_value = None

    response = client.put("/api/ligas/999/iniciar")

    assert response.status_code == 404
    assert response.json()["detail"] == "La liga que buscas iniciar no existe."

@patch("app.routers.liga.get_league_by_id")
def test_iniciar_liga_no_en_espera(mock_get_league):
    mock_liga = Ligas(id=1, estado="iniciada", id_club_creador=1)
    mock_get_league.return_value = mock_liga

    response = client.put("/api/ligas/1/iniciar")

    assert response.status_code == 400
    assert response.json()["detail"] == "La liga ya se encuentra iniciada o finalizada."

@patch("app.routers.liga.get_club_by_owner")
@patch("app.routers.liga.get_league_by_id")
def test_iniciar_liga_usuario_sin_club(mock_get_league, mock_get_club):
    mock_get_league.return_value = Ligas(id=1, estado="espera", id_club_creador=1)
    mock_get_club.return_value = None

    response = client.put("/api/ligas/1/iniciar")

    assert response.status_code == 404
    assert response.json()["detail"] == "El usuario autenticado no posee ningún club registrado."

@patch("app.routers.liga.get_club_by_owner")
@patch("app.routers.liga.get_league_by_id")
def test_iniciar_liga_usuario_no_es_creador(mock_get_league, mock_get_club):
    mock_get_league.return_value = Ligas(id=1, estado="espera", id_club_creador=2)
    mock_get_club.return_value = Club(id=1, owner_id=1)

    response = client.put("/api/ligas/1/iniciar")

    assert response.status_code == 403
    assert response.json()["detail"] == "Solo el club creador de la liga puede iniciarla."

@patch("app.routers.liga.get_convocatoria_by_id")
@patch("app.routers.liga.get_club_by_owner")
@patch("app.routers.liga.get_league_by_id")
def test_iniciar_liga_creador_no_inscripto(mock_get_league, mock_get_club, mock_get_convocatoria):
    mock_get_league.return_value = Ligas(id=1, estado="espera", id_club_creador=1)
    mock_get_club.return_value = Club(id=1, owner_id=1)
    mock_get_convocatoria.return_value = None  

    response = client.put("/api/ligas/1/iniciar")

    assert response.status_code == 400
    assert response.json()["detail"] == "El club creador debe estar inscripto en la liga para poder iniciarla."

@patch("app.routers.liga.get_convocatoria_by_id")
@patch("app.routers.liga.get_club_by_owner")
@patch("app.routers.liga.get_league_by_id")
def test_iniciar_liga_menos_de_3_equipos(mock_get_league, mock_get_club, mock_get_convocatoria):
    mock_get_league.return_value = Ligas(id=1, estado="espera", id_club_creador=1, cantidad_equipos=10)
    mock_get_club.return_value = Club(id=1, owner_id=1)
    mock_get_convocatoria.return_value = Convocatoria(id=1)

    app.dependency_overrides[get_db] = lambda: generar_db_mock(equipos_inscriptos=2)

    response = client.put("/api/ligas/1/iniciar")

    assert response.status_code == 400
    assert "La liga debe tener más de 3 integrantes" in response.json()["detail"]

@patch("app.routers.liga.get_convocatoria_by_id")
@patch("app.routers.liga.get_club_by_owner")
@patch("app.routers.liga.get_league_by_id")
def test_iniciar_liga_excede_maximo_equipos(mock_get_league, mock_get_club, mock_get_convocatoria):
    mock_get_league.return_value = Ligas(id=1, estado="espera", id_club_creador=1, cantidad_equipos=4)
    mock_get_club.return_value = Club(id=1, owner_id=1)
    mock_get_convocatoria.return_value = Convocatoria(id=1)

    app.dependency_overrides[get_db] = lambda: generar_db_mock(equipos_inscriptos=5)

    response = client.put("/api/ligas/1/iniciar")

    assert response.status_code == 400
    assert "La liga excede el número máximo de integrantes" in response.json()["detail"]