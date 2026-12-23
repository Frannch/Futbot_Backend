import pytest
from unittest.mock import patch, AsyncMock, MagicMock
from app import models
from app.websoket.partido import (
    _ejecutar_actualizacion_liga,
    _programar_actualizacion_liga,
    _tareas_actualizacion_liga,
    _persistir_partido,
)


@pytest.fixture(autouse=True)
def limpiar_tareas():
    """Limpia el diccionario global de tareas antes y después de cada test para evitar colisiones."""
    _tareas_actualizacion_liga.clear()
    yield
    _tareas_actualizacion_liga.clear()

@pytest.mark.asyncio
@patch("app.websoket.partido.SessionLocal")
@patch("app.websoket.partido.manager.broadcast_leagues", new_callable=AsyncMock)
@patch("app.websoket.partido.calcular_tabla_posiciones")
@patch("app.websoket.partido.obtener_fixture_liga")
@patch("app.websoket.partido.obtener_convocatorias_por_id_liga")
async def test_ejecutar_actualizacion_liga_exitoso(
    mock_obtener_convocatorias,
    mock_obtener_fixture,
    mock_calcular_tabla,
    mock_broadcast,
    mock_session_local
):
    """Verifica que la tarea calcule todo correctamente y emita el evento al lobby."""
    # Setup de Base de Datos y Liga
    db_mock = MagicMock()
    mock_session_local.return_value = db_mock
    
    liga_mock = MagicMock()
    liga_mock.id = 1
    db_mock.query().filter().first.return_value = liga_mock

    # Mock de 4 equipos inscriptos reales
    mock_convocatorias = [MagicMock(), MagicMock(), MagicMock(), MagicMock()]
    mock_obtener_convocatorias.return_value = mock_convocatorias

    mock_calcular_tabla.return_value = []
    mock_obtener_fixture.return_value = []

    # Ejecución con delay 0
    await _ejecutar_actualizacion_liga(id_liga=1, delay=0)

    # Verificaciones de las llamadas a base de datos y cálculos
    mock_obtener_convocatorias.assert_called_once_with(db_mock, 1)
    mock_calcular_tabla.assert_called_once_with(db_mock, 1)
    mock_obtener_fixture.assert_called_once_with(db_mock, 1, 4)

    # Verificación del WebSocket
    mock_broadcast.assert_awaited_once()
    args, kwargs = mock_broadcast.await_args
    assert kwargs["liga_id"] == 1
    assert args[0]["tipo"] == "evento_actualizacion_liga"
    assert args[0]["id_liga"] == 1
    assert "tabla_posiciones" in args[0]
    assert "fixture" in args[0]

@pytest.mark.asyncio
@patch("app.websoket.partido.asyncio.create_task")
async def test_programar_actualizacion_crea_tarea(mock_create_task):
    """Verifica que el programador cree la tarea asíncrona y la guarde en el diccionario."""
    mock_tarea = MagicMock()

    def crear_tarea_mock(coroutine):
        coroutine.close()
        return mock_tarea

    mock_create_task.side_effect = crear_tarea_mock

    _programar_actualizacion_liga(id_liga=1)

    mock_create_task.assert_called_once()
    assert 1 in _tareas_actualizacion_liga
    assert _tareas_actualizacion_liga[1] == mock_tarea


@pytest.mark.asyncio
@patch("app.websoket.partido.asyncio.create_task")
async def test_programar_actualizacion_cancela_tarea_previa(mock_create_task):
    """
    Verifica el mecanismo de Debounce: si llegan dos llamadas seguidas para la misma liga,
    la primera tarea debe ser cancelada y reemplazada por la nueva.
    """
    tarea_previa = MagicMock()
    tarea_nueva = MagicMock()
    tareas_mock = [tarea_previa, tarea_nueva]

    def crear_tarea_mock(coroutine):
        coroutine.close()
        return tareas_mock.pop(0)

    mock_create_task.side_effect = crear_tarea_mock

    # Simula que termina el primer partido
    _programar_actualizacion_liga(id_liga=2)
    assert _tareas_actualizacion_liga[2] == tarea_previa

    # Simula que termina el segundo partido inmediatamente después
    _programar_actualizacion_liga(id_liga=2)

    tarea_previa.cancel.assert_called_once()
    assert _tareas_actualizacion_liga[2] == tarea_nueva
    assert mock_create_task.call_count == 2

@patch("app.websoket.partido.SessionLocal")
@patch("app.websoket.partido._programar_actualizacion_liga")
def test_persistir_partido_liga_dispara_actualizacion(mock_programar, mock_session_local):
    """
    Verifica que al persistir y dar por finalizado un partido de liga, 
    se dispare el temporizador de actualización.
    """
    db_mock = MagicMock()
    mock_session_local.return_value = db_mock
    
    # Partido de Liga[cite: 8]
    partido_db = MagicMock()
    partido_db.id = 10
    partido_db.id_liga = 5
    partido_db.tipo = models.TipoPartidoEnum.LIGA
    partido_db.estado = models.EstadoPartidoEnum.INICIADO
    
    db_mock.query().filter().first.return_value = partido_db

    partido_runtime = MagicMock()
    partido_runtime.id_partido = 10
    partido_runtime.estado.marcador = [2, 1]

    resultado = _persistir_partido(partido_runtime, finalizado=True)

    assert resultado is True
    assert partido_db.estado == models.EstadoPartidoEnum.FINALIZADO
    db_mock.commit.assert_called_once()
    mock_programar.assert_called_once_with(5)


@patch("app.websoket.partido.SessionLocal")
@patch("app.websoket.partido._programar_actualizacion_liga")
def test_persistir_partido_amistoso_no_dispara_actualizacion(mock_programar, mock_session_local):
    """
    Verifica que si el partido NO es de liga (ej. AMISTOSO), 
    no se dispare la actualización de tablas ni fixtures.
    """
    db_mock = MagicMock()
    mock_session_local.return_value = db_mock
    
    # Partido Amistoso[cite: 8]
    partido_db = MagicMock()
    partido_db.id = 11
    partido_db.id_liga = None
    partido_db.tipo = models.TipoPartidoEnum.AMISTOSO
    partido_db.estado = models.EstadoPartidoEnum.INICIADO
    
    db_mock.query().filter().first.return_value = partido_db

    partido_runtime = MagicMock()
    partido_runtime.id_partido = 11
    partido_runtime.estado.marcador = [0, 0]

    _persistir_partido(partido_runtime, finalizado=True)

    db_mock.commit.assert_called_once()
    assert partido_db.estado == models.EstadoPartidoEnum.FINALIZADO
    mock_programar.assert_not_called()