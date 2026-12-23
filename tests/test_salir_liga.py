import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch, AsyncMock, call, ANY

from app.main import app
from app import models
from app.database import get_db
from app.auth.jwt import get_user_jwt  
from app.websoket import ligas as ligas_ws
from app.websoket.ws_manager import ConnectionManager

client = TestClient(app)

# =====================================================================
# FIXTURES
# =====================================================================

@pytest.fixture
def current_user():
    return models.User(id=1, username="testuser")


@pytest.fixture
def club_user(current_user):
    return models.Club(id=10, name="Club Test", owner_id=current_user.id)


@pytest.fixture
def liga_en_espera():
    return models.Ligas(id=5, name="Liga A", estado="espera", id_club_creador=99, cantidad_equipos=8)


@pytest.fixture
def convocatoria_club(club_user, liga_en_espera):
    return models.Convocatoria(id=100, id_club=club_user.id, id_liga=liga_en_espera.id)


@pytest.fixture
def mock_db():
    return MagicMock()


@pytest.fixture(autouse=True)
def override_dependencies(mock_db, current_user):
    """Sobreescribe las dependencias de DB y JWT globales de FastAPI."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_user_jwt] = lambda: current_user
    yield
    app.dependency_overrides.clear()

def crear_manager_test():
    manager = ConnectionManager()
    manager.active_league_connections = {}
    manager.league_connections_lock = AsyncMock()
    manager.league_connections_lock.__aenter__ = AsyncMock(return_value=None)
    manager.league_connections_lock.__aexit__ = AsyncMock(return_value=None)
    return manager

# =====================================================================
# TESTS
# =====================================================================

PREFIX = "/api/ligas"

@patch("app.routers.liga.obtener_clubes_serializados_por_liga")
@patch("app.routers.liga.emitir_cambio_ocupacion", new_callable=AsyncMock)
@patch("app.routers.liga.emitir_desinscripcion_liga", new_callable=AsyncMock)
@patch("app.routers.liga.get_convocatoria_by_id")
@patch("app.routers.liga.get_league_by_id")
@patch("app.routers.liga.get_club_by_owner")
def test_abandonar_liga_exito(
    mock_get_club,
    mock_get_league,
    mock_get_convocatoria,
    mock_emitir_ws,
    mock_emitir_ocupacion,
    mock_obtener_clubes,
    current_user,
    club_user,
    liga_en_espera,
    convocatoria_club,
    mock_db,
):
    """Caso de éxito: HTTP 200 al enviar los path parameters correctos."""
    mock_get_club.return_value = club_user
    mock_get_league.return_value = liga_en_espera
    mock_get_convocatoria.return_value = convocatoria_club
    
    # Simulamos que tras la eliminación el serializador nos devuelve una lista vacía de clubes
    mock_obtener_clubes.return_value = []

    response = client.put(f"{PREFIX}/{liga_en_espera.id}/{current_user.id}")

    assert response.status_code == 200
    assert response.json() == {"message": "Eliminado correctamente"}
    
    mock_db.delete.assert_called_once_with(convocatoria_club)
    mock_db.commit.assert_called_once()

    # Si hay 0 clubes, ocupación es 0. Estaba completa = (0+1) >= 8 (False)
    mock_emitir_ws.assert_awaited_once_with(
        id_liga=liga_en_espera.id,
        cupos_ocupados=0,
        estaba_completa=False,
        lista_liga=[]
    )
    
    # Verificamos que se haya emitido el evento de cambio de ocupación
    mock_emitir_ocupacion.assert_awaited_once_with(mock_db, liga_en_espera.id, por_abandono=True)


def test_abandonar_liga_usuario_distinto(current_user):
    """Excepción HTTP 403: id_usuario en la URL no coincide con current_user.id."""
    id_usuario_diferente = current_user.id + 999
    
    response = client.put(f"{PREFIX}/5/{id_usuario_diferente}")

    assert response.status_code == 403
    assert response.json() == {
        "detail": "No tienes permisos para realizar esta acción en nombre de otro usuario."
    }


@patch("app.routers.liga.get_club_by_owner")
def test_abandonar_liga_usuario_sin_club(mock_get_club, current_user):
    """Excepción HTTP 404: El usuario no tiene club registrado."""
    mock_get_club.return_value = None

    response = client.put(f"{PREFIX}/5/{current_user.id}")

    assert response.status_code == 404
    assert response.json() == {
        "detail": "El usuario autenticado no posee ningún club registrado."
    }


@patch("app.routers.liga.get_league_by_id")
@patch("app.routers.liga.get_club_by_owner")
def test_abandonar_liga_no_existente(
    mock_get_club, mock_get_league, current_user, club_user
):
    """Excepción HTTP 404: La liga no existe."""
    mock_get_club.return_value = club_user
    mock_get_league.return_value = None

    response = client.put(f"{PREFIX}/999/{current_user.id}")

    assert response.status_code == 404
    assert response.json() == {"detail": "La liga especificada no existe."}


@patch("app.routers.liga.get_league_by_id")
@patch("app.routers.liga.get_club_by_owner")
def test_abandonar_liga_ya_iniciada(
    mock_get_club, mock_get_league, current_user, club_user
):
    """Excepción HTTP 400: La liga ya está iniciada."""
    mock_get_club.return_value = club_user
    mock_get_league.return_value = models.Ligas(id=5, estado="iniciada", id_club_creador=99)

    response = client.put(f"{PREFIX}/5/{current_user.id}")

    assert response.status_code == 400
    assert response.json() == {
        "detail": "No es posible abandonar la liga porque ya se encuentra en juego."
    }


@patch("app.routers.liga.get_league_by_id")
@patch("app.routers.liga.get_club_by_owner")
def test_abandonar_liga_es_creador(
    mock_get_club, mock_get_league, current_user, club_user
):
    """Excepción HTTP 400: El club es el creador de la liga."""
    mock_get_club.return_value = club_user
    mock_get_league.return_value = models.Ligas(id=5, estado="espera", id_club_creador=club_user.id)

    response = client.put(f"{PREFIX}/5/{current_user.id}")

    assert response.status_code == 400
    assert response.json() == {
        "detail": "El creador de la liga no puede abandonarla. Debes eliminarla o transferir la administración."
    }


@patch("app.routers.liga.get_convocatoria_by_id")
@patch("app.routers.liga.get_league_by_id")
@patch("app.routers.liga.get_club_by_owner")
def test_abandonar_liga_club_no_inscripto(
    mock_get_club,
    mock_get_league,
    mock_get_convocatoria,
    current_user,
    club_user,
    liga_en_espera,
):
    """Excepción HTTP 404: El club no está inscripto en la liga."""
    mock_get_club.return_value = club_user
    mock_get_league.return_value = liga_en_espera
    mock_get_convocatoria.return_value = None

    response = client.put(f"{PREFIX}/5/{current_user.id}")

    assert response.status_code == 404
    assert response.json() == {
        "detail": "El club no se encuentra inscrito en esta liga."
    }

@pytest.mark.asyncio
async def test_emitir_desinscripcion_liga_no_completa():
    """Verifica que se emita únicamente el evento de actualización."""
    with patch("app.websoket.ligas.manager.broadcast_leagues", new_callable=AsyncMock) as mock_broadcast:
        # Se envía lista_liga como lista vacía para cumplir la firma de la función
        await ligas_ws.emitir_desinscripcion_liga(
            id_liga=10,
            cupos_ocupados=3,
            estaba_completa=False,
            lista_liga=[]
        )

        assert mock_broadcast.call_count == 1
        mock_broadcast.assert_called_once_with(
            {
                "tipo": "evento_liga_actualizada",
                "id_liga": 10,
                "cupos_ocupados": 3,
                "lista_liga": [], 
            },
            liga_id=10,
        )


@pytest.mark.asyncio
async def test_emitir_desinscripcion_liga_estaba_completa():
    """Verifica que se emitan ambos eventos si la liga estaba llena."""
    with patch("app.websoket.ligas.manager.broadcast_leagues", new_callable=AsyncMock) as mock_broadcast:
        await ligas_ws.emitir_desinscripcion_liga(
            id_liga=10,
            cupos_ocupados=7,
            estaba_completa=True,
            lista_liga=[]
        )

        assert mock_broadcast.call_count == 2
        # Primer evento: actualización de cupos
        assert mock_broadcast.call_args_list[0] == (
            ({
                "tipo": "evento_liga_actualizada",
                "id_liga": 10,
                "cupos_ocupados": 7,
                "lista_liga": [], 
            },),
            {"liga_id": 10},
        )
        # Segundo evento: disponibilidad
        assert mock_broadcast.call_args_list[1] == (
            ({
                "tipo": "evento_liga_disponible",
                "id_liga": 10,
                "motivo": "cupo_disponible",
            },),
            {"liga_id": 10},
        )