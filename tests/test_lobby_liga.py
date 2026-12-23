# test_liga_completo.py
import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock

# Ajusta las importaciones según la estructura de tu proyecto
from app.main import app
from app import models, schemas
from app.auth.jwt import get_user_jwt
from app.crud.liga import calcular_tabla_posiciones, obtener_fixture_liga

client = TestClient(app)

def override_get_user_jwt():
    return models.User(id=1, username="testuser", email="test@test.com")

@pytest.fixture(autouse=True)
def aislar_dependencias():
    # Setup: Se ejecuta ANTES de cada test inyectando el usuario falso
    app.dependency_overrides[get_user_jwt] = override_get_user_jwt
    yield
    # Teardown: Se ejecuta DESPUÉS de cada test limpiando el estado
    app.dependency_overrides.clear()

@patch("app.routers.liga.get_club_by_owner")
@patch("app.routers.liga.get_league_by_id")
@patch("app.routers.liga.count_spots")
@patch("app.routers.liga.calcular_tabla_posiciones")
@patch("app.routers.liga.obtener_fixture_liga")
def test_lobby_liga_exito(mock_fixture, mock_tabla, mock_spots, mock_get_league, mock_get_club):
    mock_get_club.return_value = models.Club(id=1, name="Club Test", owner_id=1)
    
    mock_liga = MagicMock()
    mock_liga.id = 1
    mock_liga.name = "Liga Test"
    mock_liga.duracion_partido = 90
    mock_liga.cantidad_equipos = 4
    mock_liga.tipo = "publica"
    mock_liga.estado = "iniciada"
    mock_get_league.return_value = mock_liga
    
    mock_spots.return_value = 4
    mock_tabla.return_value = []
    mock_fixture.return_value = []
    
    response = client.get("/api/ligas/1/lobby")
    
    assert response.status_code == 200
    data = response.json()
    assert data["Datos"]["name"] == "Liga Test"
    assert data["Datos"]["cantidad_de_equipos_insc"] == 4
    assert "fixture" in data
    assert "tablas_posiciones" in data

@patch("app.routers.liga.get_club_by_owner")
def test_lobby_liga_sin_club(mock_get_club):
    mock_get_club.return_value = None
    
    response = client.get("/api/ligas/1/lobby")
    
    assert response.status_code == 403
    assert response.json()["detail"] == "Debes tener un club para acceder al lobby de la liga"

@patch("app.routers.liga.get_club_by_owner")
@patch("app.routers.liga.get_league_by_id")
def test_lobby_liga_no_existe(mock_get_league, mock_get_club):
    mock_get_club.return_value = models.Club(id=1, name="Club Test", owner_id=1)
    mock_get_league.return_value = None
    
    response = client.get("/api/ligas/999/lobby")
    
    assert response.status_code == 404
    assert response.json()["detail"] == "La liga no existe"

@patch("app.routers.liga.get_club_by_owner")
@patch("app.routers.liga.get_league_by_id")
def test_lobby_liga_no_iniciada(mock_get_league, mock_get_club):
    mock_get_club.return_value = models.Club(id=1, name="Club Test", owner_id=1)
    
    mock_liga = MagicMock()
    mock_liga.estado = "espera"
    mock_get_league.return_value = mock_liga
    
    response = client.get("/api/ligas/1/lobby")
    
    assert response.status_code == 400
    assert response.json()["detail"] == "La liga debe estar en estado iniciado"

def test_lobby_liga_sin_autenticacion():
    # Eliminamos el mock solo durante la ejecución de este test
    app.dependency_overrides.pop(get_user_jwt, None)
    
    response = client.get("/api/ligas/1/lobby")
    
    assert response.status_code == 401

def test_calcular_tabla_posiciones_criterios_desempate():
    db = MagicMock()

    conv1 = MagicMock(id_club=1)
    conv2 = MagicMock(id_club=2)
    conv3 = MagicMock(id_club=3)

    club1 = models.Club(id=1, name="Club Alfa", photo="alfa.png")
    club2 = models.Club(id=2, name="Club Beta", photo="beta.png")
    club3 = models.Club(id=3, name="Club Gamma", photo="gamma.png")

    query_convs = MagicMock()
    query_convs.filter.return_value.all.return_value = [conv1, conv2, conv3]

    query_club = MagicMock()
    query_club.filter.return_value.first.side_effect = [club1, club2, club3]

    partido1 = MagicMock(
        id_liga=1,
        estado=models.EstadoPartidoEnum.FINALIZADO,
        id_club1=1, id_club2=2,
        goles_club1=3, goles_club2=1
    )
    partido2 = MagicMock(
        id_liga=1,
        estado=models.EstadoPartidoEnum.FINALIZADO,
        id_club1=2, id_club2=3,
        goles_club1=3, goles_club2=1
    )
    partido3 = MagicMock(
        id_liga=1,
        estado=models.EstadoPartidoEnum.FINALIZADO,
        id_club1=3, id_club2=1,
        goles_club1=3, goles_club2=1
    )
    
    query_partidos = MagicMock()
    query_partidos.filter.return_value.all.return_value = [partido1, partido2, partido3]

    def side_effect_query(entity):
        if entity == models.Convocatoria:
            return query_convs
        elif entity == models.Club:
            return query_club
        elif entity == models.Partido:
            return query_partidos
        return MagicMock()

    db.query.side_effect = side_effect_query

    tabla = calcular_tabla_posiciones(db, id_liga=1)

    assert isinstance(tabla, list)
    assert len(tabla) == 3
    assert all(isinstance(item, schemas.Posiciones) for item in tabla)


@pytest.mark.parametrize(
    ("ganador", "puntos_local", "puntos_visitante", "esperado_local", "esperado_visitante"),
    [
        (None, 0, 0, (0, 1, 0, 1), (0, 1, 0, 1)),
        (1, 2, 0, (1, 0, 0, 2), (0, 0, 1, 0)),
    ],
    ids=["empate-sin-penales", "ganador-por-penales"],
)
def test_tabla_distingue_empate_real_de_empate_resuelto_por_penales(
    ganador, puntos_local, puntos_visitante, esperado_local, esperado_visitante
):
    db = MagicMock()
    convocatorias = [MagicMock(id_club=1), MagicMock(id_club=2)]
    clubes = [
        models.Club(id=1, name="Local", photo="local.png"),
        models.Club(id=2, name="Visitante", photo="visitante.png"),
    ]
    partido = MagicMock(
        id_club1=1,
        id_club2=2,
        goles_club1=1,
        goles_club2=1,
        id_club_ganador=ganador,
        puntos_club1=puntos_local,
        puntos_club2=puntos_visitante,
    )

    query_convocatorias = MagicMock()
    query_convocatorias.filter.return_value.all.return_value = convocatorias
    query_clubes = MagicMock()
    query_clubes.filter.return_value.first.side_effect = clubes
    query_partidos = MagicMock()
    query_partidos.filter.return_value.all.return_value = [partido]

    def query_por_modelo(modelo):
        return {
            models.Convocatoria: query_convocatorias,
            models.Club: query_clubes,
            models.Partido: query_partidos,
        }[modelo]

    db.query.side_effect = query_por_modelo

    tabla = calcular_tabla_posiciones(db, id_liga=1)
    posiciones = {equipo.id_club: equipo for equipo in tabla}
    local = posiciones[1]
    visitante = posiciones[2]

    assert (local.pg, local.pe, local.pp, local.pts) == esperado_local
    assert (visitante.pg, visitante.pe, visitante.pp, visitante.pts) == esperado_visitante


def test_obtener_fixture_liga():
    db = MagicMock()
    
    club1 = models.Club(id=1, name="Local Test", photo="local.png")
    club2 = models.Club(id=2, name="Visita Test", photo="visita.png")

    partido_iniciado = MagicMock(
        id=101,
        id_liga=1,
        id_club1=1,
        id_club2=2,
        club1=club1,
        club2=club2,
        estado=models.EstadoPartidoEnum.INICIADO,
        goles_club1=1,
        goles_club2=0,
        fecha_inicio="2026-11-06T21:00:00"
    )
    
    partido_finalizado = MagicMock(
        id=102,
        id_liga=1,
        id_club1=2,
        id_club2=1,
        club1=club2,
        club2=club1,
        estado=models.EstadoPartidoEnum.FINALIZADO,
        goles_club1=2,
        goles_club2=2,
        fecha_inicio="2026-11-06T22:00:00"
    )

    query_mock = MagicMock()
    query_mock.options.return_value.filter.return_value.order_by.return_value.all.return_value = [
        partido_iniciado,
        partido_finalizado
    ]
    db.query.return_value = query_mock

    cantidad_equipos_maxima = 4
    fixture = obtener_fixture_liga(db, id_liga=1, cantidad_equipos=cantidad_equipos_maxima)

    assert len(fixture) == 2
    assert fixture[0].id_partido == 101
    assert fixture[0].estado == schemas.EstadoFixtureEnum.EN_VIVO
    assert fixture[0].club_local_nombre == "Local Test"
    assert fixture[0].fecha == 1

    assert fixture[1].id_partido == 102
    assert fixture[1].estado == schemas.EstadoFixtureEnum.FINALIZADO
    assert fixture[1].gol_club_local == 2
    assert fixture[1].gol_club_visitante == 2