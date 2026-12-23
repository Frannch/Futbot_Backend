from functools import partial

from motor import compuestas, sensores
from motor.constantes import Z_ALTO, Z_BAJO, Z_MEDIO
from motor.primitivas import AccionTick, primitivas
from motor.seguridad import NATIVAS_PERMITIDAS

def crear_namespace(vista: dict, accion: AccionTick) -> dict:
    """Prepara las funciones que el script del jugador puede invocar."""
    primitivas_listas = {}
    for nombre, funcion in primitivas.items():
        primitivas_listas[nombre] = partial(funcion, accion)

    sensores_listos = {
        "mi_posicion": partial(sensores.mi_posicion, vista),
        "posicion_pelota": partial(sensores.posicion_pelota, vista),
        "puedo_patear": partial(sensores.puedo_patear, vista),
        "id_propio": partial(sensores.id_propio, vista),
        "posicion_arco_propio": partial(sensores.posicion_arco_propio, vista),
        "posicion_arco_rival": partial(sensores.posicion_arco_rival, vista),
        "tiempo_restante": partial(sensores.tiempo_restante, vista),
        "marcador": partial(sensores.marcador, vista),
        "jugadores_propios": partial(sensores.jugadores_propios, vista),
        "jugadores_rivales": partial(sensores.jugadores_rivales, vista),
        "distancia_a": partial(sensores.distancia_a, vista),
    }

    compuestas_listas = {
        "perseguir_pelota": partial(compuestas.perseguir_pelota, vista, primitivas, accion),
        "perseguir_jugador": partial(compuestas.perseguir_jugador, primitivas, accion),
        "rematar_al_arco": partial(compuestas.rematar_al_arco, vista, primitivas, accion),
        "pasar_a": partial(compuestas.pasar_a, primitivas, accion),
        "cubrir_posicion": partial(compuestas.cubrir_posicion, primitivas, accion),
        "transportar_balon": partial(compuestas.transportar_balon, vista, primitivas, accion),
    }

    namespace = {}
    namespace.update(primitivas_listas)
    namespace.update(sensores_listos)
    namespace.update(compuestas_listas)
    namespace["Z_BAJO"] = Z_BAJO
    namespace["Z_MEDIO"] = Z_MEDIO
    namespace["Z_ALTO"] = Z_ALTO
    namespace["__builtins__"] = NATIVAS_PERMITIDAS
    return namespace


# Sin namespace, quien escriba el script tendría que conocer y pasar los datos
# internos que necesita cada función:
# pelota_x, pelota_y = sensores.posicion_pelota(vista)
# compuestas.perseguir_pelota(vista, primitivas, accion)
# primitivas["correr"](accion, 10, 10, Z_ALTO)
#
# Con namespace, esas dependencias ya están preparadas y el script usa nombres
# sencillos, sin recibir vista ni accion:
# namespace = crear_namespace(vista, accion)
# pelota_x, pelota_y = namespace["posicion_pelota"]()
# namespace["correr"](10, 10, Z_ALTO)
# namespace["perseguir_pelota"]()