"""Adaptador de convocatorias de amistoso al estado y scripts del motor."""
import asyncio
import logging
from math import ceil
from random import Random
from app import models
from app.crud.liga import calcular_tabla_posiciones, obtener_fixture_liga,obtener_convocatorias_por_id_liga
from app.websoket.ws_manager import manager

from motor.ciclo import avanzar_tick

from dataclasses import dataclass, field, replace

from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.websoket.partidos_activos import emitir_listas_partidos_activos
from motor.constantes import (
	CANCHA_ALTO,
	CANCHA_ANCHO,
	TICK_HZ,
	DT,
	FORMACION_EQUILIBRADA,
	FORMACION_DEFENSIVA,
	FORMACION_OFENSIVA,
)
from motor.estado import Jugador, Partido, Pelota

DURACION_AMISTOSO_SEGUNDOS = 60
DURACION_PAUSA_SEGUNDOS = 10
DURACION_RONDA_PENALES_SEGUNDOS = 60
DURACION_RONDA_PENALES_TICKS = DURACION_RONDA_PENALES_SEGUNDOS * TICK_HZ
_partidos_en_ejecucion: set[asyncio.Task] = set()
_partidos_en_memoria: dict[int, "PartidoAmistoso"] = {}
logger = logging.getLogger(__name__)


@dataclass
class Sustitucion:
	equipo: int
	id_jugador_sale: int
	id_jugador_entra: int


@dataclass
class PartidoAmistoso:
	id_solicitud: int
	estado: Partido
	scripts: dict[int, str]
	jugadores: dict[int, Jugador]
	suplentes: dict[int, list[int]]
	formaciones: dict[int, int]
	id_partido: int | None = None
	id_liga: int | None = None
	clubes: dict[str, dict] = field(default_factory=dict)
	convocatorias: dict[int, list[dict]] = field(default_factory=dict)
	cambios_pendientes: list[Sustitucion] = field(default_factory=list)
	pausas_procesadas: set[int] = field(default_factory=set)
	fase: str = "reglamentario"
	resultado_penales: list[int] = field(default_factory=lambda: [0, 0])
	ganador_definicion: int | None = None
	equipo_ganador: int | None = None


def registrar_partido_en_memoria(partido_amistoso: PartidoAmistoso) -> None:
	if partido_amistoso.id_partido is not None:
		_partidos_en_memoria[partido_amistoso.id_partido] = partido_amistoso


def obtener_partido_en_memoria(id_partido: int) -> PartidoAmistoso | None:
	return _partidos_en_memoria.get(id_partido)


def quitar_partido_en_memoria(partido_amistoso: PartidoAmistoso) -> None:
	if partido_amistoso.id_partido is not None:
		_partidos_en_memoria.pop(partido_amistoso.id_partido, None)


def pausas_del_partido(partido_amistoso: PartidoAmistoso) -> list[int]:
	total = partido_amistoso.estado.ticks_totales
	return sorted(
		{
			tick
			for tick in (ceil(total / 4), ceil(total / 2), ceil(total * 3 / 4))
			if tick < total
		}
	)


def proxima_pausa(partido_amistoso: PartidoAmistoso) -> int | None:
	for pausa in pausas_del_partido(partido_amistoso):
		if pausa not in partido_amistoso.pausas_procesadas:
			return pausa
	return None


def _crear_jugador(convocado: models.ConvocadoAmistoso, equipo: int) -> Jugador:
	jugador_db = convocado.jugador
	return Jugador(
		id=jugador_db.id,
		equipo=equipo,
		x=0.0,
		y=0.0,
		speed=jugador_db.speed,
		strength=jugador_db.strength,
		power=jugador_db.power,
		agility=jugador_db.agility,
		control=jugador_db.control,
	)

class AdaptadorConvocado:
    """
    Envoltura para hacer que un Detalle_Convocatoria de Liga tenga
    las mismas propiedades que un ConvocadoAmistoso para el motor.
    """
    def __init__(self, detalle: models.Detalle_Convocatoria, db: Session):
        self.jugador_id = detalle.id_jugador
        self.rol = models.RolConvocadoEnum(detalle.rol)
        
        # Carga manual de relaciones omitidas en el modelo Detalle_Convocatoria
        self.jugador = db.query(models.Jugador).filter(
            models.Jugador.id == detalle.id_jugador
        ).first()
        if self.jugador is None:
            raise ValueError(f"No se encontró el jugador ID {detalle.id_jugador}.")
        
        self.comportamiento = None
        if detalle.id_comportamiento:
            self.comportamiento = db.query(models.Comportamiento).filter(
                models.Comportamiento.id == detalle.id_comportamiento
            ).first()
            if self.comportamiento is None:
                raise ValueError(
                    f"No se encontró el comportamiento ID {detalle.id_comportamiento}."
                )

def crear_partido_liga(db: Session, id_partido: int) -> "PartidoAmistoso":
    """
    Construye en memoria el objeto de partido para una simulación de Liga
    reutilizando la estructura de PartidoAmistoso y recuperando las 
    convocatorias activas de ambos clubes en dicha liga.
    """
    partido_db = db.query(models.Partido).filter(models.Partido.id == id_partido).first()
    
    if not partido_db:
        raise ValueError(f"No se encontró el partido ID {id_partido}.")
        
    if partido_db.tipo != models.TipoPartidoEnum.LIGA:
        raise ValueError("El partido especificado no es de tipo LIGA.")

    liga = db.query(models.Ligas).filter(models.Ligas.id == partido_db.id_liga).first()
    if liga is None:
        raise ValueError("El partido de liga no tiene una liga válida asociada.")

    conv_local = db.query(models.Convocatoria).filter(
        models.Convocatoria.id_liga == partido_db.id_liga,
        models.Convocatoria.id_club == partido_db.id_club1
    ).first()

    conv_visitante = db.query(models.Convocatoria).filter(
        models.Convocatoria.id_liga == partido_db.id_liga,
        models.Convocatoria.id_club == partido_db.id_club2
    ).first()

    if not conv_local or not conv_visitante:
        raise ValueError("Faltan las convocatorias en la base de datos para instanciar el partido de liga.")

    # Mapeamos los detalles a la estructura esperada
    convocados_equipo_0 = [AdaptadorConvocado(d, db) for d in conv_local.detalles]
    convocados_equipo_1 = [AdaptadorConvocado(d, db) for d in conv_visitante.detalles]

    partido_runtime = crear_partido_amistoso(
        id_solicitud=id_partido, 
        convocados_equipo_0=convocados_equipo_0, 
        convocados_equipo_1=convocados_equipo_1,
        formacion_equipo_0=conv_local.formacion_tactica,
        formacion_equipo_1=conv_visitante.formacion_tactica,
        id_partido=id_partido,
        # La duración de la liga se expresa en minutos; el motor recibe segundos.
        duracion=liga.duracion_partido * 60,
		id_liga=partido_db.id_liga,
    )
    partido_runtime.clubes = {
        "local": {"id": partido_db.id_club1, "nombre": partido_db.club1.name},
        "visitante": {"id": partido_db.id_club2, "nombre": partido_db.club2.name},
    }
    partido_runtime.convocatorias = {
        equipo: [
            {
                "id_jugador": convocado.jugador_id,
                "nombre": convocado.jugador.name,
                "rol": convocado.rol.value,
				"id_comportamiento": (
					convocado.comportamiento.id
					if convocado.comportamiento is not None
					else None
				),
				"comportamiento": (
					convocado.comportamiento.nombre
					if convocado.comportamiento is not None
					else None
				),
            }
            for convocado in convocatoria
        ]
        for equipo, convocatoria in enumerate(
            (convocados_equipo_0, convocados_equipo_1)
        )
    }
    return partido_runtime

def crear_partido_amistoso(
	id_solicitud: int | None,
	convocados_equipo_0: list[models.ConvocadoAmistoso],
	convocados_equipo_1: list[models.ConvocadoAmistoso],
	formacion_equipo_0: int,
	formacion_equipo_1: int,
	id_partido: int | None = None,
	duracion: int = DURACION_AMISTOSO_SEGUNDOS,
	id_liga: int | None = None,
) -> PartidoAmistoso:
	"""Arma un partido amistoso con titulares posicionados según su formación."""
	convocatorias = {0: convocados_equipo_0, 1: convocados_equipo_1}
	titulares_por_equipo = {}
	suplentes: dict[int, list[int]] = {0: [], 1: []}
	for equipo, convocados in convocatorias.items():
		titulares = [item for item in convocados if item.rol == models.RolConvocadoEnum.TITULAR]
		reservas = [item for item in convocados if item.rol == models.RolConvocadoEnum.SUPLENTE]
		if len(convocados) != 6 or len(titulares) != 3 or len(reservas) != 3:
			raise ValueError(f"El equipo {equipo} necesita 3 titulares y 3 suplentes")
		titulares_por_equipo[equipo] = titulares
		suplentes[equipo] = [item.jugador_id for item in reservas]

	ids = [item.jugador_id for lista in convocatorias.values() for item in lista]
	if len(ids) != len(set(ids)):
		raise ValueError("No puede haber IDs repetidos entre las dos convocatorias")

	formaciones_validas = (
		FORMACION_EQUILIBRADA,
		FORMACION_DEFENSIVA,
		FORMACION_OFENSIVA,
	)
	if formacion_equipo_0 not in formaciones_validas:
		raise ValueError("La formación del equipo 0 debe ser 1, 2 o 3")
	if formacion_equipo_1 not in formaciones_validas:
		raise ValueError("La formación del equipo 1 debe ser 1, 2 o 3")

	posiciones = {
		0: _posiciones_formacion(formacion_equipo_0, equipo=0),
		1: _posiciones_formacion(formacion_equipo_1, equipo=1),
	}
	jugadores: dict[int, Jugador] = {}
	jugadores_en_cancha: dict[int, Jugador] = {}
	scripts: dict[int, str] = {}
	posiciones_iniciales: dict[int, tuple[float, float]] = {}

	for equipo, convocados in convocatorias.items():
		for item in convocados:
			jugador = _crear_jugador(item, equipo)
			jugadores[jugador.id] = jugador
			if item.comportamiento is not None:
				scripts[jugador.id] = item.comportamiento.codigo_python

		for indice, item in enumerate(titulares_por_equipo[equipo]):
			x, y = posiciones[equipo][indice]
			jugador = jugadores[item.jugador_id]
			jugador.x, jugador.y = x, y
			jugadores_en_cancha[jugador.id] = jugador
			posiciones_iniciales[jugador.id] = (x, y)

	estado = Partido(
		tick=0,
		ticks_totales=duracion * TICK_HZ,
		jugadores=jugadores_en_cancha,
		pelota=Pelota(CANCHA_ANCHO / 2, CANCHA_ALTO / 2, 0.0, 0.0),
		marcador=[0, 0],
		posiciones_iniciales=posiciones_iniciales,
	)
	return PartidoAmistoso(
		id_solicitud=id_solicitud,
		estado=estado,
		scripts=scripts,
		jugadores=jugadores,
		suplentes=suplentes,
		formaciones={0: formacion_equipo_0, 1: formacion_equipo_1},
		id_partido=id_partido,
		id_liga=id_liga,

	)


def _posiciones_formacion(formacion: int, equipo: int) -> list[tuple[float, float]]:
	"""Devuelve las posiciones de los titulares en orden 0, 1, 2."""
	centro_y = CANCHA_ALTO / 2
	if formacion == FORMACION_DEFENSIVA:
		# Dos atrás y el tercer titular más adelantado.
		posiciones = [(20.0, centro_y - 8.0), (20.0, centro_y + 8.0), (38.0, centro_y)]
	elif formacion == FORMACION_OFENSIVA:
		# El primer titular queda atrás; los otros dos más adelantados.
		posiciones = [(22.0, centro_y), (40.0, centro_y - 8.0), (40.0, centro_y + 8.0)]
	elif formacion == FORMACION_EQUILIBRADA:
		# Una línea de tres: atrás, medio y adelante.
		posiciones = [(18.0, centro_y), (30.0, centro_y), (42.0, centro_y)]
	else:
		raise ValueError("La formación debe ser equilibrada (1), defensiva (2) u ofensiva (3)")

	if equipo == 0:
		return posiciones
	return [(CANCHA_ANCHO - x, y) for x, y in posiciones]


def crear_mensaje_partido(
	partido_amistoso: PartidoAmistoso,
	tipo: str,
	*,
	estado: Partido | None = None,
	jugadores_visibles: list[Jugador] | None = None,
	datos_extra: dict | None = None,
) -> dict:
	"""Convierte el estado actual a datos JSON enviables por WebSocket."""
	estado = estado or partido_amistoso.estado
	mensaje = {
		"tipo": tipo,
		"id_solicitud": partido_amistoso.id_solicitud,
		"id_partido": partido_amistoso.id_partido,
		"tick": estado.tick,
		"ticks_totales": estado.ticks_totales,
		"marcador": estado.marcador.copy(),
		"resultado_penales": list(getattr(partido_amistoso, "resultado_penales", [0, 0])),
		"ganador_definicion": getattr(partido_amistoso, "ganador_definicion", None),
		"equipo_ganador": getattr(partido_amistoso, "equipo_ganador", None),
		"pelota": {
			"x": estado.pelota.x,
			"y": estado.pelota.y,
			"vx": estado.pelota.vx,
			"vy": estado.pelota.vy,
		},
		"jugadores": [
			{"id": jugador.id, "equipo": jugador.equipo, "x": jugador.x, "y": jugador.y}
			for jugador in (jugadores_visibles if jugadores_visibles is not None else estado.jugadores.values())
		],
	}
	if partido_amistoso.id_liga is not None:
		mensaje["id_liga"] = partido_amistoso.id_liga
	if tipo == "PARTIDO_INICIADO":
		if partido_amistoso.clubes:
			mensaje["clubes"] = partido_amistoso.clubes
		if partido_amistoso.convocatorias:
			mensaje["convocatorias"] = partido_amistoso.convocatorias
	if datos_extra:
		mensaje.update(datos_extra)
	if partido_amistoso.id_partido is not None:
		mensaje["id_partido"] = partido_amistoso.id_partido
	return mensaje


async def emitir_estado_fixture_liga(
	partido_amistoso: PartidoAmistoso,
	estado: str,
) -> None:
	"""Difunde marcador y estado del partido a todos los clientes del lobby."""
	if partido_amistoso.id_liga is None or partido_amistoso.id_partido is None:
		return

	await manager.broadcast_leagues(
		{
			"tipo": "evento_partido_liga",
			"id_liga": partido_amistoso.id_liga,
			"id_partido": partido_amistoso.id_partido,
			"marcador": partido_amistoso.estado.marcador.copy(),
			"estado": estado,
		},
		liga_id=partido_amistoso.id_liga,
	)





def aplicar_sustituciones_pendientes(partido_amistoso: PartidoAmistoso) -> None:
	"""Ejecuta en el estado del partido todas las sustituciones encoladas."""
	if not partido_amistoso.cambios_pendientes:
		return

	estado = partido_amistoso.estado
	jugadores = dict(estado.jugadores)
	posiciones = dict(estado.posiciones_iniciales)
	equipos_con_cambio: set[int] = set()

	for cambio in partido_amistoso.cambios_pendientes:
		if cambio.equipo in equipos_con_cambio:
			continue

		saliente = jugadores.get(cambio.id_jugador_sale)
		entrante = partido_amistoso.jugadores.get(cambio.id_jugador_entra)
		if saliente is None or entrante is None:
			continue

		x, y = saliente.x, saliente.y
		nuevo_entrante = replace(
			entrante,
			x=x,
			y=y,
			equipo=saliente.equipo,
		)
		jugadores.pop(saliente.id, None)
		jugadores[entrante.id] = nuevo_entrante
		partido_amistoso.jugadores[entrante.id] = nuevo_entrante

		posiciones.pop(saliente.id, None)
		posiciones[entrante.id] = (x, y)

		script = partido_amistoso.scripts.pop(saliente.id, None)
		if script is not None:
			partido_amistoso.scripts[entrante.id] = script

		banco = partido_amistoso.suplentes.get(cambio.equipo, [])
		if entrante.id in banco:
			banco.remove(entrante.id)

		equipos_con_cambio.add(cambio.equipo)

	partido_amistoso.estado = replace(
		estado,
		jugadores=jugadores,
		posiciones_iniciales=posiciones,
	)
	partido_amistoso.cambios_pendientes.clear()


def _ganador_definicion_si_decidida(
	resultado: list[int],
	rondas_restantes: int,
) -> int | None:
	"""Devuelve el equipo que ya no puede ser alcanzado, si existe."""
	for equipo in (0, 1):
		rival = 1 - equipo
		if resultado[equipo] > resultado[rival] + rondas_restantes:
			return equipo
	return None


def _estado_de_ronda_penal(
	jugador_local: Jugador,
	jugador_visitante: Jugador,
) -> Partido:
	"""Arma un estado 1v1 aislado, sin alterar el estado reglamentario."""
	jugadores = {
		jugador_local.id: replace(jugador_local, equipo=0, x=42.0, y=CANCHA_ALTO / 2),
		jugador_visitante.id: replace(jugador_visitante, equipo=1, x=58.0, y=CANCHA_ALTO / 2),
	}
	posiciones = {jugador.id: (jugador.x, jugador.y) for jugador in jugadores.values()}
	return Partido(
		tick=0,
		ticks_totales=DURACION_RONDA_PENALES_TICKS,
		jugadores=jugadores,
		pelota=Pelota(CANCHA_ANCHO / 2, CANCHA_ALTO / 2, 0.0, 0.0),
		marcador=[0, 0],
		posiciones_iniciales=posiciones,
	)


def _jugadores_visibles_penal(
	partido_amistoso: PartidoAmistoso,
	estado_ronda: Partido,
) -> list[Jugador]:
	"""Entrega el jugador en duelo y dos compañeros quietos por equipo."""
	visibles: list[Jugador] = []
	for equipo in (0, 1):
		seleccionado = next(
			jugador
			for jugador in estado_ronda.jugadores.values()
			if jugador.equipo == equipo
		)
		visibles.append(seleccionado)
		companeros = [
			jugador
			for jugador in partido_amistoso.estado.jugadores.values()
			if jugador.equipo == equipo and jugador.id != seleccionado.id
		]
		if len(companeros) < 2:
			raise ValueError("La definición necesita tres jugadores en cancha por equipo")
		esquina_x = 3.0 if equipo == 0 else CANCHA_ANCHO - 3.0
		for jugador, esquina_y in zip(companeros[:2], (3.0, CANCHA_ALTO - 3.0)):
			visibles.append(replace(jugador, x=esquina_x, y=esquina_y))
	return visibles


async def _simular_ronda_penal(
	partido_amistoso: PartidoAmistoso,
	usuarios: tuple[int, int],
	jugadores_por_equipo: dict[int, list[Jugador]],
	rng: Random,
	ronda: int,
) -> tuple[int, Partido]:
	"""Simula un duelo con scripts normales; al vencer el minuto decide al azar."""
	seleccionados = {
		equipo: rng.choice(jugadores_por_equipo[equipo])
		for equipo in (0, 1)
	}
	estado_ronda = _estado_de_ronda_penal(
		seleccionados[0], seleccionados[1]
	)
	await _enviar_a_usuarios(
		usuarios,
		crear_mensaje_partido(
			partido_amistoso,
			"PENALES_INICIADOS" if ronda == 1 else "PENAL_RONDA_INICIADA",
			estado=estado_ronda,
			jugadores_visibles=_jugadores_visibles_penal(
				partido_amistoso, estado_ronda
			),
			datos_extra={"ronda_penal": ronda},
		),
	)
	deadline = asyncio.get_running_loop().time() + DURACION_RONDA_PENALES_SEGUNDOS
	ganador: int | None = None

	while (
		estado_ronda.tick < estado_ronda.ticks_totales
		and asyncio.get_running_loop().time() < deadline
	):
		marcador_anterior = estado_ronda.marcador.copy()
		estado_ronda = avanzar_tick(
			estado_ronda,
			partido_amistoso.scripts,
			rng,
		)
		await _enviar_a_usuarios(
			usuarios,
			crear_mensaje_partido(
				partido_amistoso,
				"PENAL_TICK",
				estado=estado_ronda,
				jugadores_visibles=_jugadores_visibles_penal(
					partido_amistoso, estado_ronda
				),
				datos_extra={"ronda_penal": ronda},
			),
		)
		if estado_ronda.marcador != marcador_anterior:
			ganador = 0 if estado_ronda.marcador[0] > marcador_anterior[0] else 1
			break
		if estado_ronda.tick < estado_ronda.ticks_totales:
			await asyncio.sleep(DT)

	if ganador is None:
		ganador = rng.choice((0, 1))
	return ganador, estado_ronda


async def ejecutar_definicion(
	partido_amistoso: PartidoAmistoso,
	usuarios: tuple[int, int],
	rng: Random | None = None,
) -> int:
	"""Resuelve un empate reglamentario con una definición 1v1 al mejor de cinco."""
	rng = rng or Random(partido_amistoso.id_solicitud)
	partido_amistoso.fase = "definicion"
	jugadores_por_equipo = {
		equipo: [
			jugador
			for jugador in partido_amistoso.estado.jugadores.values()
			if jugador.equipo == equipo
		]
		for equipo in (0, 1)
	}
	if any(len(jugadores_por_equipo[equipo]) < 3 for equipo in (0, 1)):
		raise ValueError("La definición necesita tres jugadores en cancha por equipo")

	for ronda in range(1, 6):
		if _ganador_definicion_si_decidida(
			partido_amistoso.resultado_penales,
			6 - ronda,
		) is not None:
			break
		ganador_ronda, estado_ronda = await _simular_ronda_penal(
			partido_amistoso,
			usuarios,
			jugadores_por_equipo,
			rng,
			ronda,
		)
		partido_amistoso.resultado_penales[ganador_ronda] += 1
		await _enviar_a_usuarios(
			usuarios,
			crear_mensaje_partido(
				partido_amistoso,
				"PENAL_RONDA_FINALIZADA",
				estado=estado_ronda,
				jugadores_visibles=_jugadores_visibles_penal(
					partido_amistoso, estado_ronda
				),
				datos_extra={
					"ronda_penal": ronda,
					"ganador_ronda": ganador_ronda,
				},
			),
		)

	ganador = _ganador_definicion_si_decidida(
		partido_amistoso.resultado_penales,
		5 - sum(partido_amistoso.resultado_penales),
	)
	if ganador is None:
		# Cinco rondas con ganador siempre producen una mayoría; queda como
		# protección ante cambios futuros en las reglas de resolución.
		ganador = 0 if partido_amistoso.resultado_penales[0] > partido_amistoso.resultado_penales[1] else 1
	partido_amistoso.ganador_definicion = ganador
	partido_amistoso.equipo_ganador = ganador
	return ganador


async def _ejecutar_partido(
	partido_amistoso: PartidoAmistoso,
	usuarios: tuple[int, int],
	*,
	con_definicion: bool,
) -> PartidoAmistoso:
	"""Ejecuta el tiempo reglamentario y opcionalmente resuelve el empate."""
	"""Avanza un amistoso tick a tick y emite cada estado a ambos usuarios."""
	if partido_amistoso.id_partido is not None:
		from app.websoket.espectadores import registrar_partido_activo

		registrar_partido_activo(partido_amistoso.id_partido, partido_amistoso)
	await emitir_listas_partidos_activos(usuarios)
	await _enviar_a_usuarios(
		usuarios, crear_mensaje_partido(partido_amistoso, "PARTIDO_INICIADO")
	)
	await emitir_estado_fixture_liga(partido_amistoso, "EN_VIVO")
	rng = Random(partido_amistoso.id_solicitud)
	ticks_de_pausa = set(pausas_del_partido(partido_amistoso))
	while partido_amistoso.estado.tick < partido_amistoso.estado.ticks_totales:
		marcador_anterior = tuple(partido_amistoso.estado.marcador)
		partido_amistoso.estado = avanzar_tick(
			partido_amistoso.estado,
			partido_amistoso.scripts,
			rng,
		)
		if tuple(partido_amistoso.estado.marcador) != marcador_anterior:
			if _persistir_partido(partido_amistoso):
				await emitir_listas_partidos_activos(usuarios)
				await emitir_estado_fixture_liga(partido_amistoso, "EN_VIVO")
		await _enviar_a_usuarios(
			usuarios, crear_mensaje_partido(partido_amistoso, "PARTIDO_TICK")
		)
		if (
			partido_amistoso.estado.tick in ticks_de_pausa
			and partido_amistoso.estado.tick not in partido_amistoso.pausas_procesadas
		):
			mensaje_pausa = crear_mensaje_partido(
				partido_amistoso, "PARTIDO_PAUSADO"
			)
			mensaje_pausa["duracion_pausa_segundos"] = DURACION_PAUSA_SEGUNDOS
			await _enviar_a_usuarios(usuarios, mensaje_pausa)
			await asyncio.sleep(DURACION_PAUSA_SEGUNDOS)
			aplicar_sustituciones_pendientes(partido_amistoso)
			partido_amistoso.pausas_procesadas.add(partido_amistoso.estado.tick)
			await _enviar_a_usuarios(
				usuarios,
				crear_mensaje_partido(partido_amistoso, "PARTIDO_REANUDADO"),
			)
		if partido_amistoso.estado.tick < partido_amistoso.estado.ticks_totales:
			await asyncio.sleep(DT)

	if (
		con_definicion
		and partido_amistoso.estado.marcador[0] == partido_amistoso.estado.marcador[1]
	):
		await ejecutar_definicion(partido_amistoso, usuarios, rng)
	elif partido_amistoso.estado.marcador[0] != partido_amistoso.estado.marcador[1]:
		partido_amistoso.equipo_ganador = (
			0
			if partido_amistoso.estado.marcador[0] > partido_amistoso.estado.marcador[1]
			else 1
		)

	partido_amistoso.fase = "finalizado"
	if _persistir_partido(partido_amistoso, finalizado=True):
		await emitir_listas_partidos_activos(usuarios)
		await emitir_estado_fixture_liga(partido_amistoso, "FINALIZADO")
	await _enviar_a_usuarios(
		usuarios, crear_mensaje_partido(partido_amistoso, "PARTIDO_FINALIZADO")
	)
	return partido_amistoso


async def ejecutar_partido(
	partido_amistoso: PartidoAmistoso,
	usuarios: tuple[int, int],
) -> PartidoAmistoso:
	"""Ejecuta el partido con definición 1v1 si termina empatado."""
	return await _ejecutar_partido(
		partido_amistoso,
		usuarios,
		con_definicion=True,
	)


async def ejecutar_partido_sin_penales(
	partido_amistoso: PartidoAmistoso,
	usuarios: tuple[int, int],
) -> PartidoAmistoso:
	"""Ejecuta solo el tiempo reglamentario y finaliza incluso si hay empate."""
	return await _ejecutar_partido(
		partido_amistoso,
		usuarios,
		con_definicion=False,
	)


def _persistir_partido(partido_amistoso: PartidoAmistoso, finalizado: bool = False) -> bool:
	if partido_amistoso.id_partido is None:
		return False

	db = SessionLocal()
	try:
		partido = db.query(models.Partido).filter(
			models.Partido.id == partido_amistoso.id_partido
		).first()
		if partido is None:
			return False

		partido.goles_club1 = partido_amistoso.estado.marcador[0]
		partido.goles_club2 = partido_amistoso.estado.marcador[1]

		acab_de_finalizar = False

		partido.rondas_penales_club1 = partido_amistoso.resultado_penales[0]
		partido.rondas_penales_club2 = partido_amistoso.resultado_penales[1]

		if finalizado:
			if partido_amistoso.equipo_ganador is not None:
				indice_ganador = partido_amistoso.equipo_ganador
			elif partido.goles_club1 != partido.goles_club2:
				indice_ganador = 0 if partido.goles_club1 > partido.goles_club2 else 1
			else:
				indice_ganador = None

			partido.estado = models.EstadoPartidoEnum.FINALIZADO
			acab_de_finalizar = True

			partido.id_club_ganador = (
				(partido.id_club1, partido.id_club2)[indice_ganador]
				if indice_ganador is not None
				else None
			)
			partido.puntos_club1 = 0
			partido.puntos_club2 = 0
			if partido.tipo == models.TipoPartidoEnum.LIGA and indice_ganador is not None:
				puntos_ganador = (
					2
					if partido.goles_club1 == partido.goles_club2
					else 3
				)
				if indice_ganador == 0:
					partido.puntos_club1 = puntos_ganador
				else:
					partido.puntos_club2 = puntos_ganador
		db.commit()

		if acab_de_finalizar and partido.tipo == models.TipoPartidoEnum.LIGA:
			_programar_actualizacion_liga(partido.id_liga)

		return True
	except Exception:
		db.rollback()
		logger.exception("No se pudo persistir el estado del partido amistoso")
		return False
	finally:
		db.close()


def lanzar_partido_amistoso(
	partido_amistoso: PartidoAmistoso,
	usuarios: tuple[int, int],
	con_penales: bool = True,
) -> asyncio.Task:
	"""Inicia la simulación como tarea de fondo y mantiene una referencia activa."""
	registrar_partido_en_memoria(partido_amistoso)
	ejecutar = ejecutar_partido if con_penales else ejecutar_partido_sin_penales
	tarea = asyncio.create_task(ejecutar(partido_amistoso, usuarios))
	_partidos_en_ejecucion.add(tarea)
	tarea.add_done_callback(
		lambda tarea_finalizada: _finalizar_tarea_partido(
			tarea_finalizada, partido_amistoso
		)
	)
	return tarea


def _finalizar_tarea_partido(
	tarea: asyncio.Task,
	partido_amistoso: PartidoAmistoso,
) -> None:
	_partidos_en_ejecucion.discard(tarea)
	if partido_amistoso.id_partido is not None:
		from app.websoket.espectadores import quitar_partido_activo

		quitar_partido_activo(partido_amistoso.id_partido)
	if tarea.cancelled():
		return
	error = tarea.exception()
	if error is not None:
		logger.error(
			"Falló la ejecución de un partido amistoso",
			exc_info=(type(error), error, error.__traceback__),
		)


async def _enviar_a_usuarios(usuarios: tuple[int, int], mensaje: dict) -> None:
	id_partido = mensaje.get("id_partido")
	if id_partido is not None:
		from app.websoket.espectadores import publicar_estado

		publicar_estado(id_partido, mensaje)
	for user_id in usuarios:
		await manager.send_personal_message(mensaje, user_id)

# ─── Nota sobre async ────────────────────────────────────────────────
# async def -> la función hará await dentro (pausa y cede el control).
# def       -> la función NO hace await; solo programa/registra cosas.
#
# await coro      -> ejecuta la coroutine y espera a que termine.
# create_task(c)  -> agenda la coroutine en background y sigue al instante.
# add_done_cb(f)  -> registra f para que se llame cuando la task acabe.
#                   NO espera; es como poner una alarma y seguir durmiendo.

_tareas_actualizacion_liga: dict[int, asyncio.Task] = {}

def _programar_actualizacion_liga(id_liga: int):
    """
    Programa una tarea con retraso para actualizar la tabla y el fixture 
    de una liga tras finalizar un partido, evitando sobrecarga simultánea.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        logger.warning(
            "No se puede programar la actualización de la liga %s sin un event loop activo",
            id_liga,
        )
        return

    # Si ya hay una tarea de actualización próxima para esta liga, la cancelamos 
    # para reiniciar el conteo y evitar cálculos redundantes seguidos.
    if id_liga in _tareas_actualizacion_liga:
        _tareas_actualizacion_liga[id_liga].cancel()

    tarea = asyncio.create_task(_ejecutar_actualizacion_liga(id_liga, delay=4))
    _tareas_actualizacion_liga[id_liga] = tarea


async def _ejecutar_actualizacion_liga(id_liga: int, delay: int = 4):
    try:
        await asyncio.sleep(delay)
        
        db = SessionLocal()
        try:
            liga = db.query(models.Ligas).filter(models.Ligas.id == id_liga).first()
            if not liga:
                return

            convocatorias = obtener_convocatorias_por_id_liga(db, id_liga)
            cantidad_equipos_actual = len(convocatorias)

            tabla_posiciones = calcular_tabla_posiciones(db, id_liga)
            fixture = obtener_fixture_liga(db, id_liga, cantidad_equipos_actual)

            await manager.broadcast_leagues(
                {
                    "tipo": "evento_actualizacion_liga",
                    "id_liga": id_liga,
                    "tabla_posiciones": [t.model_dump() for t in tabla_posiciones],
                    "fixture": [f.model_dump() for f in fixture],
                },
                liga_id=id_liga,
            )
        finally:
            db.close()

    except asyncio.CancelledError:
        # La tarea fue reemplazada por la finalización de otro partido más reciente en la misma liga
        pass
    except Exception:
        logger.exception(f"Error al actualizar la tabla y fixture para la liga {id_liga}")
    finally:
        if id_liga in _tareas_actualizacion_liga:
            del _tareas_actualizacion_liga[id_liga]