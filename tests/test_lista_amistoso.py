from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch
import pytest
from fastapi import status
from fastapi.testclient import TestClient

from app.main import app
from app.database import get_db
from app.auth.jwt import get_user_jwt
from app import models

client = TestClient(app)

@pytest.fixture
def mock_user():
    """Simula al usuario autenticado recibido por el JWT."""
    user = MagicMock(spec=models.User)
    user.id = 1
    return user

@pytest.fixture
def mock_club_owner():
    """Simula el club perteneciente al usuario autenticado."""
    club = MagicMock(spec=models.Club)
    club.id = 10
    club.owner_id = 1
    club.name = "Club Rival FC"
    return club

@pytest.fixture
def mock_club_retador():
    """Simula el club que envía el desafío."""
    club = MagicMock(spec=models.Club)
    club.id = 20
    club.name = "Deportivo Retador"
    club.photo = "https://example.com/avatar.png"
    return club


# =====================================================================
# Casos de Prueba
# =====================================================================

def test_listar_amistosos_pendientes_exito(mock_user, mock_club_owner, mock_club_retador):
    """Debe retornar 200 OK y la lista de amistosos vigentes mapeados correctamente."""
    
    ahora_naive = datetime.now(timezone.utc).replace(tzinfo=None)
    fecha_exp = ahora_naive + timedelta(minutes=5)

    solicitud = MagicMock(spec=models.SolicitudAmistoso)
    solicitud.id = 100
    solicitud.id_club_retador = mock_club_retador.id  # <--- AGREGADO AQUÍ
    solicitud.id_club_rival = mock_club_owner.id
    solicitud.estado = models.EstadoSolicitudEnum.PENDIENTE
    solicitud.fecha_expiracion = fecha_exp
    solicitud.club_retador = mock_club_retador  # Relación al objeto Club

    # Configurar Mocks de base de datos
    mock_db = MagicMock()
    
    # Separar las consultas para que la primera devuelva el club y la segunda las solicitudes
    query_club = MagicMock()
    query_club.filter.return_value.first.return_value = mock_club_owner

    query_solicitudes = MagicMock()
    query_solicitudes.filter.return_value.all.return_value = [solicitud]

    def query_side_effect(model):
        if model == models.Club:
            return query_club
        if model == models.SolicitudAmistoso:
            return query_solicitudes
        return MagicMock()

    mock_db.query.side_effect = query_side_effect

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_user_jwt] = lambda: mock_user

    response = client.get("/api/amistosos/solicitudes")

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    
    assert "lista_amistosos" in data
    partidos = data["lista_amistosos"]
    assert len(partidos) == 1
    
    item = partidos[0]
    assert item["id_solicitud"] == 100
    assert item["id_club_retador"] == 20
    assert item["nombre_club_retador"] == "Deportivo Retador"
    assert item["avatar"] == "https://example.com/avatar.png"
    assert 290 <= item["tiempo_restante"] <= 300

    app.dependency_overrides.clear()


def test_listar_amistosos_usuario_sin_club(mock_user):
    """Debe retornar 404 Not Found si el usuario no tiene un club registrado."""
    mock_db = MagicMock()
    # Retorna None al buscar el club del usuario
    mock_db.query.return_value.filter.return_value.first.return_value = None

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_user_jwt] = lambda: mock_user

    response = client.get("/api/amistosos/solicitudes")

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()["detail"] == "El usuario autenticado no posee un club registrado."
    mock_db.rollback.assert_called_once()

    app.dependency_overrides.clear()


def test_listar_amistosos_lista_vacia(mock_user, mock_club_owner):
    """Debe retornar 200 OK con una lista vacía si no hay solicitudes pendientes vigentes."""
    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = mock_club_owner
    # Retorna lista vacía (sin solicitudes)
    mock_db.query.return_value.filter.return_value.all.return_value = []

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_user_jwt] = lambda: mock_user

    response = client.get("/api/amistosos/solicitudes")

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["lista_amistosos"] == []

    app.dependency_overrides.clear()


def test_listar_amistosos_error_inesperado(mock_user):
    """Debe retornar 500 Internal Server Error si ocurre una excepción no controlada en BD."""
    mock_db = MagicMock()
    # Forzar una excepción al consultar la BD
    mock_db.query.side_effect = Exception("Falla de conexión SQL")

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_user_jwt] = lambda: mock_user

    response = client.get("/api/amistosos/solicitudes")

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert response.json()["detail"] == "Error inesperado al listar las solicitudes de amistosos."
    mock_db.rollback.assert_called_once()

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_aceptar_peticion_inicia_partido_despues_de_guardar(monkeypatch):
    """Al aceptar se crea el estado del motor y se programa el streaming."""
    from types import SimpleNamespace

    from app import schemas
    from app.routers import lista_amistosos

    club_aceptante = models.Club(id=10, name="Rival", photo="rival.png", owner_id=1)
    club_retador = models.Club(id=20, name="Retador", photo="retador.png", owner_id=2)
    comportamiento = models.Comportamiento(
        id=7, nombre="Presión", codigo_python="script()", club_id=10
    )

    jugadores_retador = []
    for index in range(6):
        jugador = models.Jugador(
            id=101 + index,
            name=f"Retador {index}",
            speed=60,
            strength=60,
            power=60,
            agility=60,
            control=60,
            club_id=20,
        )
        rol = (
            models.RolConvocadoEnum.TITULAR
            if index < 3
            else models.RolConvocadoEnum.SUPLENTE
        )
        jugadores_retador.append(
            models.ConvocadoAmistoso(
                jugador_id=jugador.id,
                jugador=jugador,
                rol=rol,
                comportamiento=comportamiento,
            )
        )

    convocatoria_retador = SimpleNamespace(
        formacion_tactica=2,
        jugadores_convocados=jugadores_retador,
    )
    solicitud = SimpleNamespace(
        id_club_retador=club_retador.id,
        id_club_rival=club_aceptante.id,
        club_retador=club_retador,
        club_rival=club_aceptante,
        convocatorias=[convocatoria_retador],
        estado=models.EstadoSolicitudEnum.PENDIENTE,
    )
    current_user = SimpleNamespace(id=club_aceptante.owner_id)
    jugadores_aceptante = [
        models.Jugador(
            id=201 + index,
            name=f"Rival {index}",
            speed=60,
            strength=60,
            power=60,
            agility=60,
            control=60,
            club_id=club_aceptante.id,
        )
        for index in range(6)
    ]
    payload = schemas.SolicitarAmistosoRequest(
        formacion_tactica=3,
        jugadores_convocados=[
            schemas.ConvocadoItem(
                id_jugador=201 + index,
                rol="titular" if index < 3 else "suplente",
                comportamiento="Presión" if index < 3 else None,
            )
            for index in range(6)
        ],
    )

    monkeypatch.setattr(
        lista_amistosos,
        "get_club_by_owner",
        lambda db, owner_id: club_aceptante,
    )
    monkeypatch.setattr(
        lista_amistosos,
        "comprobar_rival",
        lambda db, club_id, request_id: solicitud,
    )
    monkeypatch.setattr(lista_amistosos, "esta_expirada", lambda request: False)
    monkeypatch.setattr(
        lista_amistosos,
        "obtener_jugadores",
        lambda db, club, ids: jugadores_aceptante,
    )
    monkeypatch.setattr(
        lista_amistosos,
        "obtener_comportamiento",
        lambda db, club, names: [comportamiento],
    )

    db = MagicMock()

    def asignar_ids(objeto):
        if isinstance(objeto, models.ConvocatoriaDelAmistoso):
            objeto.id = 301
        elif isinstance(objeto, models.Partido):
            objeto.id = 401

    db.add.side_effect = asignar_ids
    partido_runtime = object()
    crear_partido = MagicMock(return_value=partido_runtime)
    partidos_iniciados = []

    def iniciar_despues_de_commit(partido, usuarios):
        assert db.commit.call_count == 1
        partidos_iniciados.append((partido, usuarios))

    monkeypatch.setattr(lista_amistosos, "crear_partido_amistoso", crear_partido)
    monkeypatch.setattr(
        lista_amistosos,
        "lanzar_partido_amistoso",
        iniciar_despues_de_commit,
    )

    response = await lista_amistosos.aceptar_peticion(
        id_solicitud=55,
        payload=payload,
        db=db,
        current_user=current_user,
    )

    assert response.id_partido == 401
    assert response.formacion_equipo_0 == 2
    assert response.formacion_equipo_1 == 3
    crear_partido.assert_called_once()
    assert crear_partido.call_args.kwargs["convocados_equipo_0"] == jugadores_retador
    convocados_aceptante = crear_partido.call_args.kwargs["convocados_equipo_1"]
    assert len(convocados_aceptante) == 6
    assert all(item.jugador is not None for item in convocados_aceptante)
    assert [item.comportamiento for item in convocados_aceptante[:3]] == [
        comportamiento
    ] * 3
    assert all(item.comportamiento is None for item in convocados_aceptante[3:])
    assert partidos_iniciados == [(partido_runtime, (2, 1))]
    assert solicitud.estado == models.EstadoSolicitudEnum.ACEPTADO
    db.commit.assert_called_once()