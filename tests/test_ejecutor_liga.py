import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import ejecutor_liga, models
from app.crud.liga import crear_fixture_liga
from app.database import Base


@pytest.fixture
def db_factory(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False)
    monkeypatch.setattr(ejecutor_liga, "SessionLocal", factory)
    ejecutor_liga.tareas_ligas_activas.clear()
    yield factory
    ejecutor_liga.tareas_ligas_activas.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_fixture_guarda_jornadas_agrupadas_cada_seis_minutos(db_factory):
    db = db_factory()
    try:
        usuarios = [
            models.User(username=f"u{i}", email=f"u{i}@example.com", hashed_password="x")
            for i in range(4)
        ]
        db.add_all(usuarios)
        db.flush()
        clubes = [
            models.Club(name=f"c{i}", photo="x.png", owner_id=u.id)
            for i, u in enumerate(usuarios)
        ]
        db.add_all(clubes)
        db.flush()
        liga = models.Ligas(
            name="LigaFixture",
            tipo="publica",
            duracion_partido=1,
            cantidad_equipos=4,
            estado="espera",
            id_club_creador=clubes[0].id,
        )
        db.add(liga)
        db.commit()

        crear_fixture_liga(db, liga.id, [club.id for club in clubes])
        db.commit()

        jornadas = ejecutor_liga._obtener_jornadas(liga.id)
        assert len(jornadas) == 3
        assert all(len(jornada) == 2 for jornada in jornadas)

        fechas = [
            fecha
            for fecha, in db.query(models.Partido.fecha_inicio)
            .filter(models.Partido.id_liga == liga.id)
            .group_by(models.Partido.fecha_inicio)
            .order_by(models.Partido.fecha_inicio)
            .all()
        ]
        assert len(fechas) == 3
        assert (fechas[1] - fechas[0]).total_seconds() == 6 * 60
        assert (fechas[2] - fechas[1]).total_seconds() == 6 * 60
    finally:
        db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("con_penales", [True, False])
async def test_ejecutor_corre_jornadas_en_orden_y_espera_solo_entre_fechas(
    monkeypatch, con_penales,
):
    eliminar_liga = AsyncMock()
    monkeypatch.setattr(ejecutor_liga, "_eliminar_liga_finalizada", eliminar_liga)
    jornadas = [[11, 12], [21, 22], [31]]
    monkeypatch.setattr(ejecutor_liga, "_obtener_jornadas", lambda _id: jornadas)
    monkeypatch.setattr(ejecutor_liga, "_duracion_partido_segundos", lambda _id: 60)
    monkeypatch.setattr(ejecutor_liga, "_liga_con_penales", lambda _id: con_penales)
    monkeypatch.setattr(ejecutor_liga, "_jornada_finalizada", lambda _ids: True)
    monkeypatch.setattr(
        ejecutor_liga,
        "_preparar_partido",
        lambda partido_id: (SimpleNamespace(id=partido_id), (1, 2)),
    )

    acciones = []
    esperas = []

    async def esperar(segundos):
        esperas.append(segundos)
        acciones.append(("espera", segundos))

    def lanzar(partido, usuarios, *, con_penales=True):
        acciones.append(("lanzar", partido.id, con_penales))
        future = asyncio.get_running_loop().create_future()
        future.set_result((partido.id, usuarios))
        return future

    monkeypatch.setattr(ejecutor_liga, "_esperar", esperar)
    monkeypatch.setattr(ejecutor_liga, "lanzar_partido_amistoso", lanzar)

    await ejecutor_liga.ejecutar_fixture_liga(9)

    assert esperas == [60, 60, 60, 60, 60]
    assert [accion[1] for accion in acciones if accion[0] == "lanzar"] == [11, 12, 21, 22, 31]
    assert all(accion[2] is con_penales for accion in acciones if accion[0] == "lanzar")
    assert acciones[0] == ("espera", ejecutor_liga.ESPERA_INICIO_LIGA_SEGUNDOS)
    indices_esperas_60 = [
        indice
        for indice, accion in enumerate(acciones)
        if indice > 0 and accion == ("espera", 60)
    ]
    primera_jornada = acciones.index(("lanzar", 11, con_penales)), acciones.index(("lanzar", 12, con_penales))
    assert max(primera_jornada) < indices_esperas_60[0]
    segunda_jornada = acciones.index(("lanzar", 21, con_penales)), acciones.index(("lanzar", 22, con_penales))
    assert indices_esperas_60[1] < min(segunda_jornada)
    assert max(segunda_jornada) < indices_esperas_60[2]
    eliminar_liga.assert_awaited_once_with(9)


def test_eliminar_liga_finalizada_conserva_partidos_sin_liga(db_factory, monkeypatch):
    db = db_factory()
    user_local = models.User(username="local", email="local@x.test", hashed_password="x")
    user_visitante = models.User(username="visitante", email="visitante@x.test", hashed_password="x")
    db.add_all([user_local, user_visitante])
    db.flush()
    club_local = models.Club(name="Local", photo="x.jpg", owner_id=user_local.id)
    club_visitante = models.Club(name="Visitante", photo="x.jpg", owner_id=user_visitante.id)
    db.add_all([club_local, club_visitante])
    db.flush()
    liga = models.Ligas(
        name="LigaTerminada",
        tipo="publica",
        duracion_partido=1,
        cantidad_equipos=2,
        estado="iniciada",
        id_club_creador=club_local.id,
    )
    db.add(liga)
    db.flush()
    convocatoria = models.Convocatoria(
        id_liga=liga.id,
        id_club=club_local.id,
        formacion_tactica=1,
    )
    db.add(convocatoria)
    db.flush()
    jugador = models.Jugador(
        name="Convocado",
        speed=50,
        strength=50,
        power=50,
        agility=50,
        control=50,
        club_id=club_local.id,
    )
    db.add(jugador)
    db.flush()
    detalle = models.Detalle_Convocatoria(
        id_convocatoria=convocatoria.id,
        id_jugador=jugador.id,
        rol="titular",
    )
    partido = models.Partido(
        id_club1=club_local.id,
        id_club2=club_visitante.id,
        id_liga=liga.id,
        tipo=models.TipoPartidoEnum.LIGA,
        estado=models.EstadoPartidoEnum.FINALIZADO,
    )
    db.add_all([detalle, partido])
    db.commit()
    liga_id = liga.id
    convocatoria_id = convocatoria.id
    partido_id = partido.id
    db.close()

    emitir_no_disponible = AsyncMock()
    monkeypatch.setattr(
        "app.websoket.ws_ligas.emitir_liga_no_disponible", emitir_no_disponible
    )
    asyncio.run(ejecutor_liga._eliminar_liga_finalizada(liga_id))

    db = db_factory()
    try:
        assert db.query(models.Ligas).filter_by(id=liga_id).first() is None
        assert db.query(models.Convocatoria).filter_by(id_liga=liga_id).count() == 0
        assert db.query(models.Detalle_Convocatoria).filter_by(
            id_convocatoria=convocatoria_id
        ).count() == 0
        partido_restante = db.query(models.Partido).filter_by(id=partido_id).one()
        assert partido_restante.id_liga is None
    finally:
        db.close()
    emitir_no_disponible.assert_awaited_once_with(liga_id, "eliminada")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("estados", "esperas_esperadas"),
    [
        ([True, True], [60, ejecutor_liga.DESCANSO_NORMAL_SEGUNDOS]),
        (
            [False, True, True],
            [60, ejecutor_liga.REVISION_PENALES_SEGUNDOS,
             ejecutor_liga.DESCANSO_PENALES_SEGUNDOS - ejecutor_liga.REVISION_PENALES_SEGUNDOS],
        ),
        (
            [False, False, True],
            [60, ejecutor_liga.REVISION_PENALES_SEGUNDOS,
             ejecutor_liga.DESCANSO_PENALES_EXTENDIDO_SEGUNDOS - ejecutor_liga.DESCANSO_PENALES_SEGUNDOS],
        ),
    ],
)
async def test_espera_global_adaptativa_1_4_o_6_minutos(
    monkeypatch, estados, esperas_esperadas
):
    consultas = iter(estados)
    esperas = []

    async def esperar(segundos):
        esperas.append(segundos)

    async def esperar_tareas(tareas, timeout=None):
        return set(tareas), set()

    async def finalizar_tareas(*tareas, return_exceptions=False):
        return [None for _ in tareas]

    monkeypatch.setattr(ejecutor_liga, "_esperar", esperar)
    monkeypatch.setattr(ejecutor_liga.asyncio, "wait", esperar_tareas)
    monkeypatch.setattr(ejecutor_liga.asyncio, "gather", finalizar_tareas)
    monkeypatch.setattr(
        ejecutor_liga, "_jornada_finalizada", lambda _ids: next(consultas)
    )

    finalizada = await ejecutor_liga._esperar_fin_jornada(
        [1, 2], [object()], duracion_partido_segundos=60
    )

    assert finalizada is True
    assert esperas == esperas_esperadas


@pytest.mark.asyncio
async def test_jornada_sin_penales_espera_fin_y_descanso_normal(monkeypatch):
    consultas = iter([False, True, True])
    esperas = []

    async def esperar(segundos):
        esperas.append(segundos)

    async def esperar_tareas(tareas, timeout=None):
        return set(), set(tareas)

    async def finalizar_tareas(*tareas, return_exceptions=False):
        return [None for _ in tareas]

    monkeypatch.setattr(ejecutor_liga, "_esperar", esperar)
    monkeypatch.setattr(ejecutor_liga.asyncio, "wait", esperar_tareas)
    monkeypatch.setattr(ejecutor_liga.asyncio, "gather", finalizar_tareas)
    monkeypatch.setattr(
        ejecutor_liga, "_jornada_finalizada", lambda _ids: next(consultas)
    )

    finalizada = await ejecutor_liga._esperar_fin_jornada(
        [1], [object()], duracion_partido_segundos=60, con_penales=False
    )

    assert finalizada is True
    assert esperas == [60, ejecutor_liga.DESCANSO_NORMAL_SEGUNDOS]


@pytest.mark.asyncio
async def test_programar_liga_no_crea_dos_coordinadores(monkeypatch):
    gate = asyncio.Event()

    async def bloquear(_id_liga):
        await gate.wait()

    monkeypatch.setattr(ejecutor_liga, "ejecutar_fixture_liga", bloquear)
    primera = ejecutor_liga.programar_ejecucion_liga(123)
    segunda = ejecutor_liga.programar_ejecucion_liga(123)

    assert primera is segunda
    assert ejecutor_liga.tareas_ligas_activas[123] is primera
    primera.cancel()
    with pytest.raises(asyncio.CancelledError):
        await primera
