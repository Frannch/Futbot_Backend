from random import Random

from motor.ciclo import avanzar_tick, simular_partido
from motor.estado import Jugador, Partido, Pelota


def crear_jugador(jugador_id: int, equipo: int, x: float) -> Jugador:
    return Jugador(
        id=jugador_id,
        equipo=equipo,
        x=x,
        y=10.0,
        speed=100,
        strength=50,
        power=50,
        agility=50,
        control=50,
    )


def crear_partido() -> Partido:
    jugadores = {
        1: crear_jugador(1, 0, 10.0),
        2: crear_jugador(2, 1, 90.0),
    }
    return Partido(
        tick=0,
        ticks_totales=100,
        jugadores=jugadores,
        pelota=Pelota(x=50.0, y=30.0, vx=0.0, vy=0.0),
        marcador=[0, 0],
        posiciones_iniciales={1: (10.0, 10.0), 2: (90.0, 10.0)},
    )


def test_avanzar_tick_ejecuta_scripts_y_espeja_accion_del_equipo_rojo():
    partido = crear_partido()
    scripts = {
        1: "cubrir_posicion(20, 10)",
        # El equipo 1 ve su x=90 como x=10 y ataca en coordenadas espejadas.
        2: "cubrir_posicion(20, 10)",
    }

    nuevo_partido = avanzar_tick(partido, scripts, Random(0))

    assert nuevo_partido.tick == 1
    # cubrir_posicion usa Z_MEDIO (50%), por eso avanza 0.5 unidades.
    assert nuevo_partido.jugadores[1].x == 10.5
    assert nuevo_partido.jugadores[2].x == 89.5
    assert partido.tick == 0
    assert partido.jugadores[1].x == 10.0
    assert partido.jugadores[2].x == 90.0


def test_avanzar_tick_deja_quieto_al_jugador_sin_script_o_con_error():
    partido = crear_partido()

    nuevo_partido = avanzar_tick(
        partido,
        {1: "correr(20, 10, Z_ALTO)", 2: "esto_no_es_python("},
        Random(0),
    )

    assert nuevo_partido.jugadores[1].x == 11.0
    assert nuevo_partido.jugadores[2].x == 90.0


def test_simular_partido_avanza_hasta_el_tick_final():
    partido = crear_partido()
    partido.ticks_totales = 3

    partido_final = simular_partido(
        partido,
        {1: "correr(100, 10, Z_ALTO)"},
        Random(0),
    )

    assert partido_final.tick == partido_final.ticks_totales == 3
    assert partido_final.jugadores[1].x == 13.0
    # La simulación construye estados nuevos; el inicial no se modifica.
    assert partido.tick == 0
    assert partido.jugadores[1].x == 10.0


def test_simular_partido_que_ya_esta_en_el_tick_final_no_avanza():
    partido = crear_partido()
    partido.tick = partido.ticks_totales

    partido_final = simular_partido(partido, {}, Random(0))

    assert partido_final is partido