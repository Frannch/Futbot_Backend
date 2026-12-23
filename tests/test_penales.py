from dataclasses import replace
from datetime import datetime, timezone
from random import Random
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.database import Base
from app.websoket import partido as partido_ws
from motor.estado import Jugador, Partido, Pelota


@pytest.fixture
def liga_db_penales():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine, expire_on_commit=False)()
    users = [
        models.User(username=f"penal{i}", email=f"penal{i}@example.test", hashed_password="x")
        for i in range(2)
    ]
    db.add_all(users)
    db.flush()
    clubs = [
        models.Club(name=f"PenalClub{i}", photo="club.png", owner_id=users[i].id)
        for i in range(2)
    ]
    db.add_all(clubs)
    db.flush()
    liga = models.Ligas(
        name="Liga penales",
        tipo="publica",
        duracion_partido=1,
        cantidad_equipos=2,
        estado="iniciada",
        id_club_creador=clubs[0].id,
    )
    db.add(liga)
    db.flush()
    for club in clubs:
        db.add(
            models.Convocatoria(
                id_club=club.id,
                id_liga=liga.id,
                formacion_tactica=433,
            )
        )
    partido = models.Partido(
        id_club1=clubs[0].id,
        id_club2=clubs[1].id,
        id_liga=liga.id,
        tipo=models.TipoPartidoEnum.LIGA,
        estado=models.EstadoPartidoEnum.INICIADO,
        fecha_inicio=datetime.now(timezone.utc),
    )
    db.add(partido)
    db.commit()
    yield db, partido, clubs
    db.close()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def crear_partido_con_tres_jugadores_por_equipo(ticks_totales=1, id_partido=None):
    jugadores = {}
    posiciones = {}
    for equipo in (0, 1):
        for indice in range(3):
            jugador_id = equipo * 10 + indice + 1
            x = 20.0 + indice if equipo == 0 else 80.0 - indice
            jugador = Jugador(jugador_id, equipo, x, 20.0 + indice, 60, 60, 60, 60, 60)
            jugadores[jugador_id] = jugador
            posiciones[jugador_id] = (x, jugador.y)

    estado = Partido(
        tick=0,
        ticks_totales=ticks_totales,
        jugadores=jugadores,
        pelota=Pelota(50.0, 30.0, 0.0, 0.0),
        marcador=[0, 0],
        posiciones_iniciales=posiciones,
    )
    return partido_ws.PartidoAmistoso(
        id_solicitud=91,
        estado=estado,
        scripts={jugador_id: "perseguir_pelota()" for jugador_id in jugadores},
        jugadores=jugadores,
        suplentes={0: [], 1: []},
        formaciones={0: 433, 1: 433},
        id_partido=id_partido,
    )


def test_ganador_definicion_se_determina_si_el_rival_no_puede_alcanzar():
    assert partido_ws._ganador_definicion_si_decidida([3, 0], 2) == 0
    assert partido_ws._ganador_definicion_si_decidida([2, 1], 2) is None


@pytest.mark.asyncio
async def test_definicion_usa_motor_emite_tres_jugadores_y_corta_al_mejor_de_cinco(monkeypatch):
    partido = crear_partido_con_tres_jugadores_por_equipo()
    monkeypatch.setattr(partido_ws, "DURACION_RONDA_PENALES_TICKS", 1)
    monkeypatch.setattr(partido_ws, "_enviar_a_usuarios", AsyncMock())
    eventos = []

    async def capturar(_usuarios, mensaje):
        eventos.append(mensaje)

    monkeypatch.setattr(partido_ws, "_enviar_a_usuarios", capturar)

    def anotar_equipo_local(estado, _scripts, _rng):
        return replace(estado, tick=estado.tick + 1, marcador=[1, 0])

    monkeypatch.setattr(partido_ws, "avanzar_tick", anotar_equipo_local)

    ganador = await partido_ws.ejecutar_definicion(partido, (10, 20))

    ticks_penal = [evento for evento in eventos if evento["tipo"] == "PENAL_TICK"]
    rondas = [evento for evento in eventos if evento["tipo"] == "PENAL_RONDA_FINALIZADA"]
    assert ganador == 0
    assert partido.resultado_penales == [3, 0]
    assert partido.fase == "definicion"
    assert len(rondas) == 3
    assert all(len(evento["jugadores"]) == 6 for evento in ticks_penal)
    assert all(
        sum(jugador["equipo"] == equipo for jugador in evento["jugadores"]) == 3
        for evento in ticks_penal
        for equipo in (0, 1)
    )


@pytest.mark.asyncio
async def test_ronda_penal_anota_con_motor_y_comportamientos_reales(monkeypatch):
    partido = crear_partido_con_tres_jugadores_por_equipo()
    jugador_local = partido.estado.jugadores[1]
    jugador_visitante = partido.estado.jugadores[11]
    partido.estado = replace(
        partido.estado,
        jugadores={
            **partido.estado.jugadores,
            1: replace(jugador_local, speed=100),
            11: replace(jugador_visitante, speed=1),
        },
    )
    partido.scripts = {jugador_id: "pass" for jugador_id in partido.estado.jugadores}
    partido.scripts[1] = (
        "if puedo_patear():\n"
        "    rematar_al_arco()\n"
        "else:\n"
        "    perseguir_pelota()"
    )
    eventos = []

    async def capturar(_usuarios, mensaje):
        eventos.append(mensaje)

    monkeypatch.setattr(partido_ws, "_enviar_a_usuarios", capturar)
    monkeypatch.setattr(partido_ws.asyncio, "sleep", AsyncMock())

    ganador, estado_final = await partido_ws._simular_ronda_penal(
        partido,
        (10, 20),
        {0: [partido.estado.jugadores[1]], 1: [partido.estado.jugadores[11]]},
        Random(7),
        ronda=1,
    )

    assert ganador == 0
    assert estado_final.marcador == [1, 0]
    ticks = [evento for evento in eventos if evento["tipo"] == "PENAL_TICK"]
    assert ticks
    assert all(len(evento["jugadores"]) == 6 for evento in ticks)
    assert all(
        sum(jugador["equipo"] == equipo for jugador in evento["jugadores"]) == 3
        for evento in ticks
        for equipo in (0, 1)
    )


@pytest.mark.asyncio
async def test_definicion_sortea_ganador_al_vencer_el_tiempo(monkeypatch):
    partido = crear_partido_con_tres_jugadores_por_equipo()
    monkeypatch.setattr(partido_ws, "DURACION_RONDA_PENALES_TICKS", 0)
    monkeypatch.setattr(partido_ws, "_enviar_a_usuarios", AsyncMock())
    monkeypatch.setattr(partido_ws, "avanzar_tick", MagicMock())

    ganador = await partido_ws.ejecutar_definicion(partido, (10, 20))

    assert ganador in (0, 1)
    assert 3 <= sum(partido.resultado_penales) <= 5
    assert partido.resultado_penales[ganador] > partido.resultado_penales[1 - ganador]


@pytest.mark.asyncio
async def test_partido_empatado_ejecuta_penales_y_notifica_ganador(monkeypatch):
    partido = crear_partido_con_tres_jugadores_por_equipo()
    enviar = AsyncMock()
    persistir = MagicMock(return_value=True)
    monkeypatch.setattr(partido_ws, "avanzar_tick", lambda estado, _scripts, _rng: replace(estado, tick=1))
    async def ganar_visitante(partido_runtime, _usuarios, _rng):
        partido_runtime.resultado_penales = [2, 3]
        partido_runtime.ganador_definicion = 1
        partido_runtime.equipo_ganador = 1
        return 1

    definicion = AsyncMock(side_effect=ganar_visitante)
    monkeypatch.setattr(partido_ws, "ejecutar_definicion", definicion)
    monkeypatch.setattr(partido_ws, "_enviar_a_usuarios", enviar)
    monkeypatch.setattr(partido_ws, "_persistir_partido", persistir)
    monkeypatch.setattr(partido_ws, "emitir_listas_partidos_activos", AsyncMock())

    await partido_ws.ejecutar_partido(partido, (10, 20))

    definicion.assert_awaited_once()
    assert persistir.call_args.kwargs == {"finalizado": True}
    mensaje_final = enviar.await_args.args[1]
    assert mensaje_final["tipo"] == "PARTIDO_FINALIZADO"
    assert mensaje_final["equipo_ganador"] == 1


@pytest.mark.asyncio
async def test_partido_empatado_completa_definicion_con_motor_real(monkeypatch):
    partido = crear_partido_con_tres_jugadores_por_equipo(ticks_totales=1)
    partido.scripts = {jugador_id: "pass" for jugador_id in partido.estado.jugadores}
    eventos = []

    async def capturar(_usuarios, mensaje):
        eventos.append(mensaje)

    monkeypatch.setattr(partido_ws, "_enviar_a_usuarios", capturar)
    monkeypatch.setattr(partido_ws, "_persistir_partido", MagicMock(return_value=False))
    monkeypatch.setattr(partido_ws, "emitir_listas_partidos_activos", AsyncMock())
    monkeypatch.setattr(partido_ws.asyncio, "sleep", AsyncMock())

    resultado = await partido_ws.ejecutar_partido(partido, (10, 20))

    assert resultado.estado.marcador == [0, 0]
    assert resultado.ganador_definicion in (0, 1)
    assert resultado.equipo_ganador == resultado.ganador_definicion
    assert sum(resultado.resultado_penales) == 5
    finales = [evento for evento in eventos if evento["tipo"] == "PARTIDO_FINALIZADO"]
    assert len(finales) == 1
    assert finales[0]["equipo_ganador"] == resultado.ganador_definicion
    assert finales[0]["marcador"] == [0, 0]
    assert finales[0]["resultado_penales"] == resultado.resultado_penales


@pytest.mark.asyncio
async def test_partido_no_empatado_no_ejecuta_penales(monkeypatch):
    partido = crear_partido_con_tres_jugadores_por_equipo()
    enviar = AsyncMock()
    monkeypatch.setattr(
        partido_ws,
        "avanzar_tick",
        lambda estado, _scripts, _rng: replace(estado, tick=1, marcador=[1, 0]),
    )
    definicion = AsyncMock()
    monkeypatch.setattr(partido_ws, "ejecutar_definicion", definicion)
    monkeypatch.setattr(partido_ws, "_enviar_a_usuarios", enviar)
    monkeypatch.setattr(partido_ws, "_persistir_partido", MagicMock(return_value=True))
    monkeypatch.setattr(partido_ws, "emitir_listas_partidos_activos", AsyncMock())

    await partido_ws.ejecutar_partido(partido, (10, 20))

    definicion.assert_not_awaited()
    assert partido.equipo_ganador == 0
    assert enviar.await_args.args[1]["tipo"] == "PARTIDO_FINALIZADO"


@pytest.mark.asyncio
async def test_ejecutar_partido_sin_penales_finaliza_empatado_sin_definicion(monkeypatch):
    partido = crear_partido_con_tres_jugadores_por_equipo(ticks_totales=1)
    enviar = AsyncMock()
    definicion = AsyncMock()
    persistir = MagicMock(return_value=True)
    monkeypatch.setattr(
        partido_ws,
        "avanzar_tick",
        lambda estado, _scripts, _rng: replace(estado, tick=1),
    )
    monkeypatch.setattr(partido_ws, "ejecutar_definicion", definicion)
    monkeypatch.setattr(partido_ws, "_enviar_a_usuarios", enviar)
    monkeypatch.setattr(partido_ws, "_persistir_partido", persistir)
    monkeypatch.setattr(partido_ws, "emitir_listas_partidos_activos", AsyncMock())

    resultado = await partido_ws.ejecutar_partido_sin_penales(partido, (10, 20))

    definicion.assert_not_awaited()
    assert resultado.estado.marcador == [0, 0]
    assert resultado.resultado_penales == [0, 0]
    assert resultado.equipo_ganador is None
    assert resultado.fase == "finalizado"
    assert persistir.call_args.kwargs == {"finalizado": True}
    assert enviar.await_args.args[1]["tipo"] == "PARTIDO_FINALIZADO"


def test_persistencia_de_penales_y_puntos_de_liga(liga_db_penales, monkeypatch):
    db, partido_db, clubs = liga_db_penales
    partido_db.estado = models.EstadoPartidoEnum.INICIADO
    db.commit()
    partido = crear_partido_con_tres_jugadores_por_equipo(
        ticks_totales=0,
        id_partido=partido_db.id,
    )
    partido.estado = replace(partido.estado, marcador=[1, 1])
    partido.resultado_penales = [2, 3]
    partido.ganador_definicion = 1
    partido.equipo_ganador = 1
    session_factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    monkeypatch.setattr(partido_ws, "SessionLocal", session_factory)

    assert partido_ws._persistir_partido(partido, finalizado=True)
    db.expire_all()

    assert partido_db.goles_club1 == 1
    assert partido_db.goles_club2 == 1
    assert partido_db.rondas_penales_club1 == 2
    assert partido_db.rondas_penales_club2 == 3
    assert partido_db.id_club_ganador == clubs[1].id
    assert partido_db.puntos_club1 == 0
    assert partido_db.puntos_club2 == 2




def test_victoria_reglamentaria_de_liga_otorga_tres_puntos(liga_db_penales, monkeypatch):
    db, partido_db, clubs = liga_db_penales
    partido = crear_partido_con_tres_jugadores_por_equipo(
        ticks_totales=0,
        id_partido=partido_db.id,
    )
    partido.estado = replace(partido.estado, marcador=[2, 1])
    partido.equipo_ganador = 0
    monkeypatch.setattr(
        partido_ws,
        "SessionLocal",
        sessionmaker(bind=db.get_bind(), expire_on_commit=False),
    )

    assert partido_ws._persistir_partido(partido, finalizado=True)
    db.expire_all()

    assert partido_db.id_club_ganador == clubs[0].id
    assert partido_db.puntos_club1 == 3
    assert partido_db.puntos_club2 == 0
