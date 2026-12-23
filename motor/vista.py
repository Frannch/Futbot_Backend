from motor.estado import Jugador, Partido, Pelota
from dataclasses import replace
from motor.constantes import (
    CANCHA_ANCHO,
    ARCO_Y_CENTRO
)
from motor.step import _esta_a_distancia_de_pateo

# siempre se juega como si el arco propio estuviera en x=0.0
# como en Clash Royale, siempre sos el azul (equipo 0)
# se deben espejear patear y moverse del equipo rojo (equipo 1)
def _espejar_x(equipo: int, x: float) -> float:
    """El equipo 1 ve la cancha espejada para que siempre ataque hacia x = 100."""
    if equipo == 0:
        return x
    else: 
        return CANCHA_ANCHO-x

def _jugador_simple(jugador: Jugador, equipo: int) -> dict:
    return {"id": jugador.id, "x": _espejar_x(equipo, jugador.x), "y": jugador.y}


def jugador_vista(partido: Partido, jugador_id: int) -> dict:
    """Construye la vista del partido para un jugador específico."""
    equipo = partido.jugadores[jugador_id].equipo

    jugador_espejado = _jugador_simple(partido.jugadores[jugador_id], equipo)

    propios_espejados = {}
    for id, jugador in partido.jugadores.items():
        if jugador.equipo == equipo:
            propios_espejados[id] = _jugador_simple(jugador, equipo)

    rival_espejados = {}
    for id, jugador in partido.jugadores.items():
        if jugador.equipo != equipo:
            rival_espejados[id] = _jugador_simple(jugador, equipo)

    pelota_espejada = {"x": _espejar_x(equipo, partido.pelota.x), "y": partido.pelota.y}

    # [propios, rivales]
    if equipo == 0:
        marcador = partido.marcador.copy()
    else:
        marcador = [partido.marcador[1], partido.marcador[0]]

    vista = {
        "jugador": jugador_espejado,
        "pelota": pelota_espejada,
        "marcador": marcador,
        "tiempo_restante": partido.ticks_totales - partido.tick,
        "equipo_propio": propios_espejados,
        "equipo_rival": rival_espejados,
        "arco_propio": {"x": 0.0, "y": ARCO_Y_CENTRO},
        "arco_rival": {"x": CANCHA_ANCHO, "y": ARCO_Y_CENTRO},
        "puede_patear": _esta_a_distancia_de_pateo(partido.jugadores[jugador_id], partido.pelota),
    }
    return vista

def desespejar_accion(equipo: int, accion):
    """Devuelve la acción en coordenadas reales antes de entrar a step."""
    tipo, x, y, z = accion
    return (tipo, _espejar_x(equipo, x), y, z)