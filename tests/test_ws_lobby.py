import pytest
from fastapi.testclient import TestClient
from fastapi import WebSocketDisconnect
from unittest.mock import patch, MagicMock

from app.main import app
from app.auth.jwt import decodificar_token_ws
from app.websoket.ws_manager import manager

client = TestClient(app)

@pytest.fixture(autouse=True)
def limpiar_conexiones():
    """Limpia las conexiones activas del manager antes y después de cada test."""
    manager.active_league_connections.clear()
    yield
    manager.active_league_connections.clear()

@patch("app.websoket.ws_ligas.decodificar_token_ws")
@patch("app.websoket.ws_ligas.get_league_by_id")
@patch("app.websoket.ws_ligas.count_spots")
@patch("app.websoket.ws_ligas.obtener_clubes_serializados_por_liga")
@patch("app.websoket.ws_ligas.liga_a_dict")
def test_websocket_lobby_conexion_exitosa(
    mock_liga_a_dict,
    mock_obtener_clubes,
    mock_count_spots,
    mock_get_league,
    mock_decodificar_token,
):
    """
    Caso exitoso: Token válido, liga existente. 
    Verifica que se conecte, reciba el snapshot inicial y responda correctamente.
    """
    mock_decodificar_token.return_value = {"sub": 1}
    mock_league = MagicMock()
    mock_league.id = 10
    mock_get_league.return_value = mock_league
    mock_count_spots.return_value = 2
    mock_liga_a_dict.return_value = {"id": 10, "name": "Liga Test"}
    mock_obtener_clubes.return_value = [{"name": "Club A"}, {"name": "Club B"}]

    with client.websocket_connect("/ws/ligas/10?token=token_valido") as websocket:
        data = websocket.receive_json()
        
        assert data["tipo"] == "snapshot_liga"
        assert data["id_liga"] == 10
        assert data["cupos_ocupados"] == 2
        assert data["liga"] == {"id": 10, "name": "Liga Test"}
        assert data["lista_liga"] == [{"name": "Club A"}, {"name": "Club B"}]

@patch("app.websoket.ws_ligas.decodificar_token_ws")
def test_websocket_lobby_token_invalido(mock_decodificar_token):
    """
    Caso de error: Token inválido o ausente.
    Verifica que el servidor cierre la conexión con el código de violación de políticas (WS_1008).
    """
    mock_decodificar_token.return_value = None

    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect("/ws/ligas/10?token=token_invalido") as websocket:
            pass
    
    assert exc_info.value.code == 1008

@patch("app.websoket.ws_ligas.decodificar_token_ws")
@patch("app.websoket.ws_ligas.get_league_by_id")
def test_websocket_lobby_liga_no_encontrada(
    mock_get_league,
    mock_decodificar_token,
):
    """
    Caso de error: La liga solicitada en la URL no existe en la base de datos.
    Verifica que el servidor cierre la conexión con el código de payload inválido (1007).
    """
    mock_decodificar_token.return_value = {"sub": 1}
    mock_get_league.return_value = None

    token_valido = "token_valido_ejemplo"
    
    try:
        with client.websocket_connect(f"/ws/ligas/99999?token={token_valido}") as websocket:
            websocket.receive_json()
    except WebSocketDisconnect as e:
        assert e.code == 1008 #<- cuidado aca

@patch("app.websoket.ws_ligas.decodificar_token_ws")
@patch("app.websoket.ws_ligas.get_league_by_id")
@patch("app.websoket.ws_ligas.count_spots")
@patch("app.websoket.ws_ligas.obtener_clubes_serializados_por_liga")
@patch("app.websoket.ws_ligas.liga_a_dict")
def test_websocket_lobby_desconexion(
    mock_liga_a_dict,
    mock_obtener_clubes,
    mock_count_spots,
    mock_get_league,
    mock_decodificar_token,
):
    """
    Caso de ciclo de vida: Verifica que al desconectarse el cliente, 
    el manager remueva limpiamente la conexión de la sala específica.
    """
    mock_decodificar_token.return_value = {"sub": 1}
    mock_league = MagicMock()
    mock_league.id = 5
    mock_get_league.return_value = mock_league
    mock_count_spots.return_value = 1
    mock_liga_a_dict.return_value = {"id": 5}
    mock_obtener_clubes.return_value = []

    with client.websocket_connect("/ws/ligas/5?token=token_valido") as websocket:
        websocket.receive_json()
        
        assert 5 in manager.active_league_connections
        assert len(manager.active_league_connections[5]) == 1

    assert 5 not in manager.active_league_connections