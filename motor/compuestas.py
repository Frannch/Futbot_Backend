from motor.constantes import Z_BAJO, Z_MEDIO, Z_ALTO, CANCHA_ANCHO
from motor import sensores
from motor.primitivas import AccionTick


def perseguir_pelota(vista: dict, primitivas: dict, accion: AccionTick):
    x, y = sensores.posicion_pelota(vista)
    primitivas["correr"](accion, x, y, Z_ALTO)


def perseguir_jugador(primitivas: dict, accion: AccionTick, jugador: dict):
    primitivas["correr"](accion, jugador["x"], jugador["y"], Z_ALTO)




def rematar_al_arco(vista: dict, primitivas: dict, accion: AccionTick):
    x, y = sensores.posicion_arco_rival(vista)
    primitivas["patearConFuerza"](accion, x, y, Z_ALTO)


def pasar_a(primitivas: dict, accion: AccionTick, compañero: dict):
    primitivas["patearConFuerza"](
        accion,
        compañero["x"],
        compañero["y"],
        Z_BAJO
    )

def cubrir_posicion(primitivas: dict, accion: AccionTick, x: float, y: float):
    primitivas["correr"](accion, x, y, Z_MEDIO)

def transportar_balon(vista: dict, primitivas: dict, accion: AccionTick):
    if sensores.puedo_patear(vista):
        x, y = sensores.posicion_arco_rival(vista)
        primitivas["patearConFuerza"](accion, x, y, Z_BAJO)
    else:
        x, y = sensores.posicion_pelota(vista)
        primitivas["correr"](accion, x, y, Z_ALTO)