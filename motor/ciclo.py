from random import Random

from motor.estado import Partido
from motor.ejecutor import ejecutar_script
from motor.step import Accion, step
from motor.vista import desespejar_accion, jugador_vista


def avanzar_tick(
	partido: Partido,
	scripts: dict[int, str],
	rng: Random,
) -> Partido:
	"""Ejecuta los scripts de los jugadores y avanza el partido un tick"""
	acciones: dict[int, Accion] = {}

	for jugador_id, jugador in partido.jugadores.items():
		codigo = scripts.get(jugador_id)
		if codigo is None:
			continue

		vista = jugador_vista(partido, jugador_id)
		accion = ejecutar_script(codigo, vista)
		if accion is None:
			continue

		acciones[jugador_id] = desespejar_accion(jugador.equipo, accion)

	return step(partido, acciones, rng)


def simular_partido(
	partido: Partido,
	scripts: dict[int, str],
	rng: Random,
) -> Partido:
	"""Avanza el partido tick por tick hasta alcanzar ticks_totales"""
	while partido.tick < partido.ticks_totales:
		partido = avanzar_tick(partido, scripts, rng)
	return partido
