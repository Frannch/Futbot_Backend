
from dataclasses import dataclass


@dataclass
class Jugador:
    id: int
    equipo: int  # 0 o 1
    x: float
    y: float
    speed: int
    strength: int
    power: int
    agility: int
    control: int
    cooldown_pateo: int = 0



@dataclass
class Pelota:
    x: float
    y: float
    vx: float
    vy: float


@dataclass
class Partido:

    tick: int
    ticks_totales: int
    jugadores: dict[int, Jugador]
    pelota: Pelota
    marcador: list[int]
    posiciones_iniciales: dict[int, tuple[float, float]]
