import sys
import time

from motor.constantes import TIMEOUT_SCRIPT_S
from motor.namespace import crear_namespace
from motor.primitivas import AccionTick


def _crear_controlador_timeout(limite: float):
	deadline = time.monotonic() + limite

	def controlar(_marco, evento, _arg):
		if evento == "line" and time.monotonic() >= deadline:
			raise TimeoutError
		return controlar

	return controlar


def ejecutar_script(codigo: str, vista: dict) -> tuple | None:
	"""Ejecuta el script con timeout compatible con Windows y Unix."""
	accion = AccionTick()
	namespace = crear_namespace(vista, accion)
	controlador_anterior = sys.gettrace()

	try:
		sys.settrace(_crear_controlador_timeout(TIMEOUT_SCRIPT_S))
		exec(codigo, namespace)
	except Exception:
		# También descarta acciones parciales si el script falla o vence el tiempo.
		return None
	finally:
		sys.settrace(controlador_anterior)

	return accion.accion
