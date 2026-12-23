

from dataclasses import replace
from math import ceil, hypot, isfinite
from random import Random

from motor.constantes import (
    ARCO_MITAD_ANCHO,
    ARCO_Y_CENTRO,
    CANCHA_ALTO,
    CANCHA_ANCHO,
    COOLDOWN_PATEO_BASE_TICKS,
    COOLDOWN_PATEO_MIN_TICKS,
    DT,
    PELOTA_FRICCION,
    PELOTA_VEL_MAX,
    PELOTA_VEL_MIN,
    RADIO_PATEO,
    RADIO_PATEO_BONUS_CONTROL,
    VEL_MAX,
)
from motor.estado import Jugador, Partido, Pelota

Accion = tuple[str, float, float, float]


def _limitar(valor: float, minimo: float, maximo: float) -> float:

    return max(minimo, min(valor, maximo))


def _mover_jugador(jugador: Jugador, accion: Accion | None) -> Jugador:

    if accion is None or accion[0] != "correr":
        # Sin accion valida se queda quieto
        return replace(jugador)

    _, destino_x, destino_y, intensidad = accion
    destino_x = _limitar(destino_x, 0.0, CANCHA_ANCHO)
    destino_y = _limitar(destino_y, 0.0, CANCHA_ALTO)
    intensidad = _limitar(intensidad, 0.0, 100.0)

    diferencia_x = destino_x - jugador.x
    diferencia_y = destino_y - jugador.y
    distancia = hypot(diferencia_x, diferencia_y)
    distancia_paso = VEL_MAX * (jugador.speed / 100.0) * (intensidad / 100.0) * DT

    if distancia == 0.0 or distancia_paso == 0.0:
        return replace(jugador)

    if distancia <= distancia_paso:
        nueva_x = destino_x
        nueva_y = destino_y
    else:
        proporcion = distancia_paso / distancia
        nueva_x = jugador.x + diferencia_x * proporcion
        nueva_y = jugador.y + diferencia_y * proporcion

    return replace(jugador, x=nueva_x, y=nueva_y)


def radio_pateo_jugador(jugador: Jugador) -> float:
    control = _limitar(jugador.control, 0, 100)
    return RADIO_PATEO + RADIO_PATEO_BONUS_CONTROL * (control / 100.0)



def cooldown_pateo_ticks(agilidad: int) -> int:
    agilidad = _limitar(agilidad, 0, 100)
    cooldown = ceil(COOLDOWN_PATEO_BASE_TICKS * (100 - agilidad) / 100) #redondeo para arriba
    return max(COOLDOWN_PATEO_MIN_TICKS, cooldown)


def _esta_a_distancia_de_pateo(jugador: Jugador, pelota: Pelota) -> bool:

    distancia = hypot(pelota.x - jugador.x, pelota.y - jugador.y)
    return distancia <= radio_pateo_jugador(jugador)


def _mover_pelota(pelota: Pelota) -> Pelota:
    """Mueve la pelota según su velocidad actual y aplica fricción del tick."""
    nueva_x = pelota.x + pelota.vx * DT
    nueva_y = pelota.y + pelota.vy * DT

    nueva_vx = pelota.vx * PELOTA_FRICCION
    nueva_vy = pelota.vy * PELOTA_FRICCION

    rapidez = hypot(nueva_vx, nueva_vy)
    if rapidez < PELOTA_VEL_MIN:
        nueva_vx = 0.0
        nueva_vy = 0.0

    return Pelota(x=nueva_x, y=nueva_y, vx=nueva_vx, vy=nueva_vy)


def _patear_pelota(
    pelota: Pelota,
    destino_x: float,
    destino_y: float,
    intensidad: float,
    stat_pateo: float,
) -> Pelota:

    if not (isfinite(destino_x) and isfinite(destino_y)):
        return replace(pelota)

    intensidad = _limitar(intensidad, 0.0, 100.0)
    stat_pateo = _limitar(stat_pateo, 0.0, 100.0)

    diferencia_x = destino_x - pelota.x
    diferencia_y = destino_y - pelota.y
    distancia = hypot(diferencia_x, diferencia_y)

    if distancia == 0.0:
        # Sin direccion definida: la pelota conserva su velocidad.
        return replace(pelota)

    rapidez = PELOTA_VEL_MAX * (stat_pateo / 100.0) * (intensidad / 100.0)
    velocidad_x = (diferencia_x / distancia) * rapidez
    velocidad_y = (diferencia_y / distancia) * rapidez

    return replace(pelota, vx=velocidad_x, vy=velocidad_y)


def _accion_nula(jugador: Jugador) -> Accion:
    return ("correr", jugador.x, jugador.y, 0.0)


def _decidir_accion(jugador: Jugador, pelota: Pelota, accion: Accion | None) -> Accion:
    """Devuelve siempre una accion valida"""
    if type(accion) is not tuple or len(accion) != 4:
        return _accion_nula(jugador)

    tipo, x, y, z = accion
    if tipo not in ("correr", "patear"):
        return _accion_nula(jugador)
    for valor in (x, y, z):
        if type(valor) not in (int, float) or not isfinite(valor):
            return _accion_nula(jugador)

    if tipo == "patear":
        if jugador.cooldown_pateo > 0 or not _esta_a_distancia_de_pateo(jugador, pelota):
            return _accion_nula(jugador)

    return accion

def _resolver_disputa(candidatos: list[Jugador], rng: Random) -> Jugador | None:
    """Elige al pateador con más strength y desempata al azar."""
    if not candidatos:
        return None

    strength_maximo = candidatos[0].strength
    for jugador in candidatos:
        if jugador.strength > strength_maximo:
            strength_maximo = jugador.strength

    empatados = []
    for jugador in candidatos:
        if jugador.strength == strength_maximo:
            empatados.append(jugador)

    if len(empatados) == 1:
        return empatados[0]

    # Si hay más de uno, rng elige uno de los empatados.
    return rng.choice(empatados)

def _rebotar_pelota(pelota: Pelota) -> Pelota:
    """Refleja la pelota """
    x, y, vx, vy = pelota.x, pelota.y, pelota.vx, pelota.vy

    if x < 0.0:
        x, vx = -x, -vx
    elif x > CANCHA_ANCHO:
        x, vx = 2 * CANCHA_ANCHO - x, -vx

    if y < 0.0:
        y, vy = -y, -vy
    elif y > CANCHA_ALTO:
        y, vy = 2 * CANCHA_ALTO - y, -vy

    return Pelota(x=x, y=y, vx=vx, vy=vy)

def _anotar_gol(partido: Partido) -> Partido:
    """Si hubo gol actualiza pelota, marcador y jugadores"""
    pelota = partido.pelota
    marcador = partido.marcador.copy()
    if pelota.x < 0.0 and ARCO_Y_CENTRO - ARCO_MITAD_ANCHO <= pelota.y <= ARCO_Y_CENTRO + ARCO_MITAD_ANCHO:
        marcador[1] += 1  # Equipo 1 anota
        pelota = Pelota(x=CANCHA_ANCHO / 2, y=CANCHA_ALTO / 2, vx=0.0, vy=0.0)
        jugadores = {}
        for jugador_id, jugador in partido.jugadores.items():
            x, y = partido.posiciones_iniciales.get(jugador_id, (jugador.x, jugador.y))
            jugadores[jugador_id] = replace(jugador, x=x, y=y)
        return replace(partido, marcador=marcador, pelota=pelota, jugadores=jugadores)
    elif pelota.x > CANCHA_ANCHO and ARCO_Y_CENTRO - ARCO_MITAD_ANCHO <= pelota.y <= ARCO_Y_CENTRO + ARCO_MITAD_ANCHO:
        marcador[0] += 1  # Equipo 0 anota
        pelota = Pelota(x=CANCHA_ANCHO / 2, y=CANCHA_ALTO / 2, vx=0.0, vy=0.0)
        jugadores = {}
        for jugador_id, jugador in partido.jugadores.items():
            x, y = partido.posiciones_iniciales.get(jugador_id, (jugador.x, jugador.y))
            jugadores[jugador_id] = replace(jugador, x=x, y=y)
        return replace(partido, marcador=marcador, pelota=pelota, jugadores=jugadores)

    

    return replace(partido, marcador=marcador, pelota=pelota)

def step(
    partido: Partido,
    acciones: dict[int, Accion],rng: Random

) -> Partido:
    """Calcula y devuelve el estado nuevo de un tick."""
    #diccionario de acciones validas en un tick
    acciones_validas={}
    for jugador_id, accion in acciones.items():
        acciones_validas[jugador_id] = _decidir_accion(
            partido.jugadores[jugador_id], partido.pelota, accion
        )

    #ver quienes quieren patear la pelota
    pateadores=[]
    for jugador_id, accion in acciones_validas.items():
        if accion[0]=="patear":
            pateadores.append(partido.jugadores[jugador_id])

    #resolver disputa de pateo
    pateador=_resolver_disputa(pateadores, rng)

    #hacer que los candidatos no hagan nada
    for jugador in pateadores:
        if jugador is not pateador:
            acciones_validas[jugador.id] = _accion_nula(jugador)
    #patear la pelota si hay un pateador
    pelota = partido.pelota
    if pateador is not None:
        accion_pateo=acciones_validas[pateador.id]
        pelota=_patear_pelota(
            partido.pelota,
            accion_pateo[1],
            accion_pateo[2],
            accion_pateo[3],
            pateador.power,
        )
    
    pelota_antes = pelota
    pelota = _mover_pelota(pelota_antes)
    mover_jugadores = {}
    for jugador_id, jugador in partido.jugadores.items():
        accion = acciones_validas.get(jugador_id)
        jugador_actualizado = _mover_jugador(jugador, accion)
        cooldown = max(0, jugador.cooldown_pateo - 1)
        if pateador is not None and jugador_id == pateador.id:
            cooldown = cooldown_pateo_ticks(jugador.agility)
        jugador_actualizado = replace(jugador_actualizado, cooldown_pateo=cooldown)
        mover_jugadores[jugador_id] = jugador_actualizado

    nuevo= Partido(
        tick=partido.tick + 1,
        ticks_totales=partido.ticks_totales,
        jugadores=mover_jugadores,
        pelota=pelota,
        marcador=partido.marcador.copy(),
        posiciones_iniciales=partido.posiciones_iniciales,
    )
    #gol o rebote
    nuevo=_anotar_gol(nuevo)
    if nuevo.marcador != partido.marcador:
        #si hay gol
        return nuevo
    else:
        return replace(nuevo, pelota=_rebotar_pelota(nuevo.pelota))


