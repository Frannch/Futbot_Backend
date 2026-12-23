from unittest.mock import MagicMock, patch
from fastapi import HTTPException, status
import pytest

from app.models import Club, Comportamiento, Jugador, Ligas, User
from app.schemas import DetalleConvocatoriaBase, LigaCreate
from app.routers.liga import crear_liga_con_convocatoria

import asyncio
from unittest.mock import AsyncMock, patch


def crear(**kwargs):
    with patch("app.routers.liga.emitir_liga_creada", new=AsyncMock()):
        return asyncio.run(crear_liga_con_convocatoria(**kwargs))

@pytest.fixture
def mock_db():
    """Mock de la sesión de SQLAlchemy."""
    return MagicMock()


@pytest.fixture
def mock_user():
    """Usuario autenticado simulado."""
    user = MagicMock(spec=User)
    user.id = 1
    return user


@pytest.fixture
def mock_club():
    """Club asignado al usuario."""
    club = MagicMock(spec=Club)
    club.id = 10
    club.owner_id = 1
    club.name = "Boca Juniors" 
    club.photo = "url_escudo"  

    return club


@pytest.fixture
def valid_payload():
    """Payload válido con 6 jugadores (3 titulares con comportamiento, 3 suplentes)."""
    jugadores = [
        DetalleConvocatoriaBase(id_jugador=1, rol="Titular", comportamiento="Presión Alta"),
        DetalleConvocatoriaBase(id_jugador=2, rol="Titular", comportamiento="Contraataque"),
        DetalleConvocatoriaBase(id_jugador=3, rol="Titular", comportamiento="Posesión"),
        DetalleConvocatoriaBase(id_jugador=4, rol="Suplente", comportamiento=None),
        DetalleConvocatoriaBase(id_jugador=5, rol="Suplente", comportamiento=None),
        DetalleConvocatoriaBase(id_jugador=6, rol="Suplente", comportamiento=None),
    ]
    return LigaCreate(
        name="Liga Master",
        password=None,
        duracion_partido=90,
        cantidad_equipos=10,
        formacion_tactica=1,
        jugadores_convocados=jugadores,
    )

def crear_mock_jugadores_db(ids=[1, 2, 3, 4, 5, 6]):
    lista = []
    for j_id in ids:
        j = MagicMock(spec=Jugador)
        j.id = j_id
        lista.append(j)
    return lista

def crear_mock_comportamientos_db(nombres=["Presión Alta", "Contraataque", "Posesión"]):
    lista = []
    for idx, nombre in enumerate(nombres, start=1):
        c = MagicMock(spec=Comportamiento)
        c.id_comportamiento = idx
        c.nombre = nombre
        lista.append(c)
    return lista


# =========================================================
# CASOS DE PRUEBA
# =========================================================

def test_crear_liga_publica_exito(mock_db, mock_user, mock_club, valid_payload):
    """Debe crear una liga pública exitosamente e insertar convocatoria/detalles."""
    def query_side_effect(model):
        query_mock = MagicMock()
        if model == Club:
            query_mock.filter.return_value.first.return_value = mock_club
        elif model == Ligas:
            query_mock.filter.return_value.first.return_value = None
        elif model == Jugador:
            query_mock.filter.return_value.all.return_value = crear_mock_jugadores_db()
        elif model == Comportamiento:
            query_mock.filter.return_value.all.return_value = crear_mock_comportamientos_db()
        return query_mock

    mock_db.query.side_effect = query_side_effect

    def mock_refresh_side_effect(instancia):
        instancia.id = 100
        instancia.id_club_creador = 10

    mock_db.refresh.side_effect = mock_refresh_side_effect

    resultado = crear(payload=valid_payload, db=mock_db, current_user=mock_user)

    assert mock_db.flush.call_count == 2
    assert mock_db.commit.called
    assert mock_db.refresh.called
    assert mock_db.add.call_args_list[0].args[0].con_penales is True

    assert resultado.id_liga == 100
    assert resultado.owner_id == 10


def test_crear_liga_sin_penales_persiste_opcion(mock_db, mock_user, mock_club, valid_payload):
    valid_payload.con_penales = False

    def query_side_effect(model):
        query_mock = MagicMock()
        if model == Club:
            query_mock.filter.return_value.first.return_value = mock_club
        elif model == Ligas:
            query_mock.filter.return_value.first.return_value = None
        elif model == Jugador:
            query_mock.filter.return_value.all.return_value = crear_mock_jugadores_db()
        elif model == Comportamiento:
            query_mock.filter.return_value.all.return_value = crear_mock_comportamientos_db()
        return query_mock

    mock_db.query.side_effect = query_side_effect
    mock_db.refresh.side_effect = lambda liga: setattr(liga, "id", 101)

    crear(payload=valid_payload, db=mock_db, current_user=mock_user)

    assert mock_db.add.call_args_list[0].args[0].con_penales is False

def test_crear_liga_privada_exito(mock_db, mock_user, mock_club, valid_payload):
    """Debe clasificar la liga como 'privada' y aplicar hash a la contraseña."""
    valid_payload.password = "secret123"

    def query_side_effect(model):
        query_mock = MagicMock()
        if model == Club:
            query_mock.filter.return_value.first.return_value = mock_club
        elif model == Ligas:
            query_mock.filter.return_value.first.return_value = None
        elif model == Jugador:
            query_mock.filter.return_value.all.return_value = crear_mock_jugadores_db()
        elif model == Comportamiento:
            query_mock.filter.return_value.all.return_value = crear_mock_comportamientos_db()
        return query_mock

    mock_db.query.side_effect = query_side_effect

    def mock_refresh_side_effect(instancia):
        instancia.id = 200
        instancia.id_club_creador = 10

    mock_db.refresh.side_effect = mock_refresh_side_effect

    with patch("app.routers.liga.hash_password", return_value="hashed_secret123") as mock_hash:
        resultado = crear(payload=valid_payload, db=mock_db, current_user=mock_user)
        
        mock_hash.assert_called_once_with("secret123")
        assert mock_db.commit.called
        assert resultado.id_liga == 200
        assert resultado.owner_id == 10


def test_error_409_nombre_liga_duplicado(mock_db, mock_user, mock_club, valid_payload):
    """Debe lanzar HTTP 409 si el nombre de la liga ya existe."""
    def query_side_effect(model):
        query_mock = MagicMock()
        if model == Club:
            query_mock.filter.return_value.first.return_value = mock_club
        elif model == Ligas:
            query_mock.filter.return_value.first.return_value = MagicMock()
        return query_mock

    mock_db.query.side_effect = query_side_effect

    with pytest.raises(HTTPException) as exc_info:
        crear(payload=valid_payload, db=mock_db, current_user=mock_user)

    assert exc_info.value.status_code == status.HTTP_409_CONFLICT
    assert "El nombre de la liga ya está en uso" in exc_info.value.detail
    assert mock_db.rollback.called


def test_error_400_jugadores_duplicados_en_payload(mock_db, mock_user, mock_club, valid_payload):
    """Debe lanzar HTTP 400 si la lista enviada repite un id_jugador."""
    valid_payload.jugadores_convocados[1].id_jugador = 1

    def query_side_effect(model):
        query_mock = MagicMock()
        if model == Club:
            query_mock.filter.return_value.first.return_value = mock_club
        elif model == Ligas:
            query_mock.filter.return_value.first.return_value = None
        return query_mock

    mock_db.query.side_effect = query_side_effect

    with pytest.raises(HTTPException) as exc_info:
        crear(payload=valid_payload, db=mock_db, current_user=mock_user)

    assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST
    assert "duplicados" in exc_info.value.detail.lower()
    assert mock_db.rollback.called


def test_error_400_jugador_no_pertenece_al_club(mock_db, mock_user, mock_club, valid_payload):
    """Debe lanzar HTTP 400 si uno de los jugadores no existe o no pertenece al club."""
    def query_side_effect(model):
        query_mock = MagicMock()
        if model == Club:
            query_mock.filter.return_value.first.return_value = mock_club
        elif model == Ligas:
            query_mock.filter.return_value.first.return_value = None
        elif model == Jugador:
            query_mock.filter.return_value.all.return_value = []
        return query_mock

    mock_db.query.side_effect = query_side_effect

    with pytest.raises(HTTPException) as exc_info:
        crear(payload=valid_payload, db=mock_db, current_user=mock_user)

    assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST
    assert "no existe o no pertenece a tu club" in exc_info.value.detail
    assert mock_db.rollback.called


def test_error_400_cantidad_titulares_invalida(mock_db, mock_user, mock_club, valid_payload):
    """Debe lanzar HTTP 400 si la convocatoria no tiene exactamente 3 titulares."""
    valid_payload.jugadores_convocados[3].rol = "Titular"
    valid_payload.jugadores_convocados[3].comportamiento = "Posesión"

    def query_side_effect(model):
        query_mock = MagicMock()
        if model == Club:
            query_mock.filter.return_value.first.return_value = mock_club
        elif model == Ligas:
            query_mock.filter.return_value.first.return_value = None
        elif model == Jugador:
            query_mock.filter.return_value.all.return_value = crear_mock_jugadores_db()
        elif model == Comportamiento:
            query_mock.filter.return_value.all.return_value = crear_mock_comportamientos_db()
        return query_mock

    mock_db.query.side_effect = query_side_effect

    with pytest.raises(HTTPException) as exc_info:
        crear(payload=valid_payload, db=mock_db, current_user=mock_user)

    assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST
    assert "3 jugadores titulares" in exc_info.value.detail.lower()
    assert mock_db.rollback.called


def test_error_400_titular_sin_comportamiento(mock_db, mock_user, mock_club, valid_payload):
    """Debe lanzar HTTP 400 si un titular no especifica comportamiento."""
    valid_payload.jugadores_convocados[0].comportamiento = None

    def query_side_effect(model):
        query_mock = MagicMock()
        if model == Club:
            query_mock.filter.return_value.first.return_value = mock_club
        elif model == Ligas:
            query_mock.filter.return_value.first.return_value = None
        elif model == Jugador:
            query_mock.filter.return_value.all.return_value = crear_mock_jugadores_db()
        return query_mock

    mock_db.query.side_effect = query_side_effect

    with pytest.raises(HTTPException) as exc_info:
        crear(payload=valid_payload, db=mock_db, current_user=mock_user)

    assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST
    assert "debe tener un comportamiento asignado" in exc_info.value.detail.lower()
    assert mock_db.rollback.called


def test_error_400_comportamiento_inexistente_en_club(mock_db, mock_user, mock_club, valid_payload):
    """Debe lanzar HTTP 400 si el texto del comportamiento no existe para ese club."""
    def query_side_effect(model):
        query_mock = MagicMock()
        if model == Club:
            query_mock.filter.return_value.first.return_value = mock_club
        elif model == Ligas:
            query_mock.filter.return_value.first.return_value = None
        elif model == Jugador:
            query_mock.filter.return_value.all.return_value = crear_mock_jugadores_db()
        elif model == Comportamiento:
            query_mock.filter.return_value.all.return_value = [] 
        return query_mock

    mock_db.query.side_effect = query_side_effect

    with pytest.raises(HTTPException) as exc_info:
        crear(payload=valid_payload, db=mock_db, current_user=mock_user)

    assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST
    assert "no existe para este club" in exc_info.value.detail
    assert mock_db.rollback.called

def test_error_400_suplente_con_comportamiento(mock_db, mock_user, mock_club, valid_payload):
    """Debe lanzar HTTP 400 si un jugador suplente incluye un comportamiento asignado."""
    valid_payload.jugadores_convocados[3].comportamiento = "Presión Alta"

    def query_side_effect(model):
        query_mock = MagicMock()
        if model == Club:
            query_mock.filter.return_value.first.return_value = mock_club
        elif model == Ligas:
            query_mock.filter.return_value.first.return_value = None
        elif model == Jugador:
            query_mock.filter.return_value.all.return_value = crear_mock_jugadores_db()
        elif model == Comportamiento:
            query_mock.filter.return_value.all.return_value = crear_mock_comportamientos_db()
        return query_mock

    mock_db.query.side_effect = query_side_effect

    with pytest.raises(HTTPException) as exc_info:
        crear(payload=valid_payload, db=mock_db, current_user=mock_user)

    assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST
    assert "el jugador suplente con id 4 no debe tener un comportamiento asignado." in exc_info.value.detail.lower()
    assert mock_db.rollback.called

def test_excepcion_inesperada_hace_rollback(mock_db, mock_user, mock_club, valid_payload):
    """Verifica que un fallo no controlado en BD lance HTTP 500 y ejecute rollback."""
    mock_db.commit.side_effect = Exception("Fallo de conexión SQL fatal")

    def query_side_effect(model):
        query_mock = MagicMock()
        if model == Club:
            query_mock.filter.return_value.first.return_value = mock_club
        elif model == Ligas:
            query_mock.filter.return_value.first.return_value = None
        elif model == Jugador:
            query_mock.filter.return_value.all.return_value = crear_mock_jugadores_db()
        elif model == Comportamiento:
            query_mock.filter.return_value.all.return_value = crear_mock_comportamientos_db()
        return query_mock

    mock_db.query.side_effect = query_side_effect

    with pytest.raises(HTTPException) as exc_info:
        crear(payload=valid_payload, db=mock_db, current_user=mock_user)

    assert exc_info.value.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert "error inesperado" in exc_info.value.detail.lower()

    assert mock_db.rollback.called