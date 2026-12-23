import signal

from motor.constantes import TIMEOUT_SCRIPT_S
from motor.namespace import crear_namespace
from motor.primitivas import AccionTick


def _interrumpir_script(_senal, _marco):
	raise TimeoutError


def ejecutar_script(codigo: str, vista: dict) -> tuple | None:
	"""Ejecuta el script con timeout; devuelve None ante error o sin acción."""
	accion = AccionTick()
	namespace = crear_namespace(vista, accion)

	try:
		handler_anterior = signal.signal(signal.SIGALRM, _interrumpir_script)
	except ValueError:
		# SIGALRM solo puede usarse desde el hilo principal de Python.
		return None

	try:
		signal.setitimer(signal.ITIMER_REAL, TIMEOUT_SCRIPT_S)
		exec(codigo, namespace)
	except Exception:
		# También descarta acciones parciales si el script falla o vence el tiempo.
		return None
	finally:
		signal.setitimer(signal.ITIMER_REAL, 0)
		signal.signal(signal.SIGALRM, handler_anterior)

	return accion.accion
