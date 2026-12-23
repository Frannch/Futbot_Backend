from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.websoket import partido as partido_ws
from motor.estado import Jugador, Partido, Pelota


def crear_partido_amistoso():
    jugador = Jugador(1, 0, 5.0, 30.0, 60, 60, 60, 60, 60)
    estado = Partido(
        tick=0,
        ticks_totales=2,
        jugadores={1: jugador},
        pelota=Pelota(50.0, 30.0, 0.0, 0.0),
        marcador=[0, 0],
        posiciones_iniciales={1: (5.0, 30.0)},
    )
    return partido_ws.PartidoAmistoso(
        id_solicitud=42,
        estado=estado,
        scripts={1: "perseguir_pelota()"},
        jugadores={1: jugador},
        suplentes={0: [], 1: []},
        formaciones={0: 433, 1: 433},
    )


def test_crear_mensaje_partido_contiene_snapshot_json():
    partido = crear_partido_amistoso()

    mensaje = partido_ws.crear_mensaje_partido(partido, "PARTIDO_TICK")

    assert mensaje["tipo"] == "PARTIDO_TICK"
    assert mensaje["id_solicitud"] == 42
    assert mensaje["tick"] == 0
    assert mensaje["marcador"] == [0, 0]
    assert mensaje["pelota"]["x"] == 50.0
    assert mensaje["jugadores"] == [{"id": 1, "equipo": 0, "x": 5.0, "y": 30.0}]


def test_crear_mensaje_partido_incluye_liga_para_cargar_contexto_de_direccion():
    partido = crear_partido_amistoso()
    partido.id_liga = 9

    mensaje = partido_ws.crear_mensaje_partido(partido, "PARTIDO_INICIADO")

    assert mensaje["id_liga"] == 9


def test_crear_mensaje_partido_usa_estado_alternativo_de_penales():
    partido = crear_partido_amistoso()
    estado_ronda = replace(
        partido.estado,
        tick=7,
        pelota=Pelota(13.0, 24.0, 1.0, -1.0),
    )

    mensaje = partido_ws.crear_mensaje_partido(
        partido,
        "PENAL_RONDA_INICIADA",
        estado=estado_ronda,
    )

    assert mensaje["tick"] == 7
    assert mensaje["pelota"]["x"] == 13.0
    assert mensaje["pelota"]["y"] == 24.0


@pytest.mark.asyncio
async def test_ejecutar_partido_aplica_sustituciones_al_terminar_la_pausa(monkeypatch):
    saliente = Jugador(1, 0, 5.0, 30.0, 60, 60, 60, 60, 60)
    entrante = Jugador(4, 0, 0.0, 0.0, 60, 60, 60, 60, 60)
    estado = Partido(
        tick=0,
        ticks_totales=4,
        jugadores={1: saliente},
        pelota=Pelota(50.0, 30.0, 0.0, 0.0),
        marcador=[0, 0],
        posiciones_iniciales={1: (5.0, 30.0)},
    )
    partido = partido_ws.PartidoAmistoso(
        id_solicitud=42,
        estado=estado,
        scripts={1: "perseguir_pelota()"},
        jugadores={1: saliente, 4: entrante},
        suplentes={0: [4], 1: []},
        formaciones={0: 433, 1: 433},
    )
    partido.cambios_pendientes.append(
        partido_ws.Sustitucion(
            equipo=0,
            id_jugador_sale=1,
            id_jugador_entra=4,
        )
    )

    def avanzar_un_tick(estado_actual, _scripts, _rng):
        tick = estado_actual.tick + 1
        marcador = [1, 0] if tick == estado_actual.ticks_totales else estado_actual.marcador
        return replace(estado_actual, tick=tick, marcador=marcador)

    jugadores_en_eventos: dict[str, list[set[int]]] = {}
    enviar = AsyncMock()

    async def registrar_evento(_usuarios, mensaje):
        jugadores_en_eventos.setdefault(mensaje["tipo"], []).append(
            set(partido.estado.jugadores)
        )
        await enviar(_usuarios, mensaje)

    monkeypatch.setattr(partido_ws, "avanzar_tick", avanzar_un_tick)
    monkeypatch.setattr(partido_ws.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(partido_ws, "_persistir_partido", MagicMock(return_value=False))
    monkeypatch.setattr(partido_ws, "emitir_listas_partidos_activos", AsyncMock())
    monkeypatch.setattr(partido_ws, "_enviar_a_usuarios", registrar_evento)

    await partido_ws.ejecutar_partido(partido, (10, 20))

    assert jugadores_en_eventos["PARTIDO_PAUSADO"][0] == {1}
    assert jugadores_en_eventos["PARTIDO_REANUDADO"][0] == {4}
    assert 1 not in partido.estado.jugadores
    assert 4 in partido.estado.jugadores
    assert partido.scripts[4] == "perseguir_pelota()"


@pytest.mark.asyncio
async def test_ejecutar_partido_refresca_listado_al_iniciar_marcar_y_finalizar(monkeypatch):
    partido = crear_partido_amistoso()
    estado_con_gol = replace(partido.estado, tick=1, marcador=[1, 0])
    estado_final = replace(partido.estado, tick=2, marcador=[1, 0])
    monkeypatch.setattr(
        partido_ws,
        "avanzar_tick",
        lambda estado, _scripts, _rng: estado_con_gol if estado.tick == 0 else estado_final,
    )
    persistir = MagicMock(return_value=True)
    publicar = AsyncMock()
    enviar = AsyncMock()
    monkeypatch.setattr(partido_ws, "_persistir_partido", persistir)
    monkeypatch.setattr(partido_ws, "emitir_listas_partidos_activos", publicar)
    monkeypatch.setattr(partido_ws, "_enviar_a_usuarios", enviar)
    monkeypatch.setattr(partido_ws.asyncio, "sleep", AsyncMock())

    await partido_ws.ejecutar_partido(partido, (10, 20))

    assert persistir.call_count == 2
    assert persistir.call_args_list[-1].kwargs == {"finalizado": True}
    assert publicar.await_count == 3
    assert [call.args[0] for call in publicar.await_args_list] == [(10, 20)] * 3
    assert enviar.await_args_list[-1].args[1]["tipo"] == "PARTIDO_FINALIZADO"


@pytest.mark.asyncio
async def test_ejecutar_partido_se_pausa_en_cada_cuarto_durante_diez_segundos(monkeypatch):
    partido = crear_partido_amistoso()
    partido.estado = replace(partido.estado, ticks_totales=8)
    esperas = []

    def avanzar_un_tick(estado, _scripts, _rng):
        tick = estado.tick + 1
        marcador = [1, 0] if tick == estado.ticks_totales else estado.marcador
        return replace(estado, tick=tick, marcador=marcador)

    async def registrar_espera(segundos):
        esperas.append(segundos)

    enviar = AsyncMock()
    monkeypatch.setattr(partido_ws, "avanzar_tick", avanzar_un_tick)
    monkeypatch.setattr(partido_ws, "_persistir_partido", MagicMock(return_value=False))
    monkeypatch.setattr(partido_ws, "emitir_listas_partidos_activos", AsyncMock())
    monkeypatch.setattr(partido_ws, "_enviar_a_usuarios", enviar)
    monkeypatch.setattr(partido_ws.asyncio, "sleep", registrar_espera)

    await partido_ws.ejecutar_partido(partido, (10, 20))

    mensajes = []
    for llamada in enviar.await_args_list:
        mensaje = llamada.args[1]
        mensajes.append(mensaje)

    pausas = []
    reanudaciones = []
    for mensaje in mensajes:
        if mensaje["tipo"] == "PARTIDO_PAUSADO":
            pausas.append(mensaje)
        elif mensaje["tipo"] == "PARTIDO_REANUDADO":
            reanudaciones.append(mensaje)

    ticks_de_pausa = []
    duraciones_de_pausa = []
    for pausa in pausas:
        ticks_de_pausa.append(pausa["tick"])
        duraciones_de_pausa.append(pausa["duracion_pausa_segundos"])

    ticks_de_reanudacion = []
    for reanudacion in reanudaciones:
        ticks_de_reanudacion.append(reanudacion["tick"])

    cantidad_de_pausas_de_diez_segundos = 0
    for espera in esperas:
        if espera == partido_ws.DURACION_PAUSA_SEGUNDOS:
            cantidad_de_pausas_de_diez_segundos += 1

    assert ticks_de_pausa == [2, 4, 6]
    assert duraciones_de_pausa == [10, 10, 10]
    assert ticks_de_reanudacion == [2, 4, 6]
    assert cantidad_de_pausas_de_diez_segundos == 3
    assert partido.estado.tick == partido.estado.ticks_totales

