import pytest
from random import Random

from motor.estado import Jugador, Partido, Pelota
from motor.step import step


def crear_partido(jugador: Jugador) -> Partido:
    return Partido(
        tick=0,
        ticks_totales=600,
        jugadores={jugador.id: jugador},
        pelota=Pelota(x=50.0, y=30.0, vx=0.0, vy=0.0),
        marcador=[0, 0],
        posiciones_iniciales={jugador.id: (jugador.x, jugador.y)},
    )


def crear_jugador(x: float = 10.0, y: float = 10.0, speed: int = 60) -> Jugador:
    return Jugador(
        id=1,
        equipo=0,
        x=x,
        y=y,
        speed=speed,
        strength=60,
        power=60,
        agility=60,
        control=60,
    )


def test_correr_mueve_segun_speed_intensidad_y_dt():
    partido = crear_partido(crear_jugador())

    nuevo_partido = step(partido, {1: ("correr", 50.0, 10.0, 50.0)}, Random(0))

    # 10 unidades/s * 0.60 de speed * 0.50 de intensidad * 0.1 s = 0.3.
    assert nuevo_partido.jugadores[1].x == 10.3
    assert nuevo_partido.jugadores[1].y == 10.0
    assert nuevo_partido.tick == 1


def test_intensidad_cero_no_mueve_al_jugador():
    partido = crear_partido(crear_jugador())

    nuevo_partido = step(partido, {1: ("correr", 50.0, 10.0, 0.0)}, Random(0))

    assert nuevo_partido.jugadores[1].x == 10.0
    assert nuevo_partido.jugadores[1].y == 10.0


def test_llega_al_destino_sin_sobrepasarlo():
    partido = crear_partido(crear_jugador(x=9.8, y=10.0))

    nuevo_partido = step(partido, {1: ("correr", 10.0, 10.0, 50.0)}, Random(0))

    assert nuevo_partido.jugadores[1].x == 10.0
    assert nuevo_partido.jugadores[1].y == 10.0


def test_recorta_destino_y_intensidad_a_los_limites():
    partido = crear_partido(crear_jugador(x=99.8, y=10.0))

    nuevo_partido = step(partido, {1: ("correr", 150.0, 10.0, 150.0)}, Random(0))

    # Destino x se recorta a 100 y z a 100; el paso sería 0.6, pero solo
    # quedan 0.2 unidades hasta el borde.
    assert nuevo_partido.jugadores[1].x == 100.0


def test_jugador_sin_accion_se_queda_quieto_y_estado_original_no_cambia():
    jugador = crear_jugador()
    partido = crear_partido(jugador)

    nuevo_partido = step(partido, {}, Random(0))

    assert nuevo_partido.jugadores[1].x == 10.0
    assert nuevo_partido.jugadores[1] is not jugador
    assert partido.jugadores[1].x == 10.0
    assert partido.tick == 0
    assert nuevo_partido.tick == 1


def test_step_mueve_pelota_y_aplica_friccion():
    partido = crear_partido(crear_jugador())
    partido.pelota = Pelota(x=50.0, y=30.0, vx=10.0, vy=-5.0)

    nuevo_partido = step(partido, {}, Random(0))

    # Primero se mueve 0.1 segundos; después su velocidad baja un 2%.
    assert nuevo_partido.pelota.x == pytest.approx(51.0)
    assert nuevo_partido.pelota.y == pytest.approx(29.5)
    assert nuevo_partido.pelota.vx == pytest.approx(9.8)
    assert nuevo_partido.pelota.vy == pytest.approx(-4.9)
    # step devuelve un estado nuevo y deja intacto el estado recibido.
    assert partido.pelota.x == 50.0
    assert partido.pelota.vx == 10.0


def test_step_detiene_pelota_cuando_rapidez_es_menor_al_minimo():
    partido = crear_partido(crear_jugador())
    partido.pelota = Pelota(x=50.0, y=30.0, vx=0.05, vy=0.0)

    nuevo_partido = step(partido, {}, Random(0))

    # La pelota avanza con su velocidad del inicio del tick y luego se detiene.
    assert nuevo_partido.pelota.x == pytest.approx(50.005)
    assert nuevo_partido.pelota.vx == 0.0
    assert nuevo_partido.pelota.vy == 0.0
