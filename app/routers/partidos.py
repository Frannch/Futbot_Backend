from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import models, schemas
from app.auth.jwt import get_user_jwt
from app.crud.amistosos import obtener_jugadores
from app.crud.club import get_club_by_owner
from app.crud.comportamientos import (
	get_comportamiento_by_id,
	get_comportamiento_by_nombre,
)
from app.database import get_db
from app.websoket.partido import (
	Sustitucion,
	obtener_partido_en_memoria,
	proxima_pausa,
)

router = APIRouter(prefix="/api/partidos", tags=["Partidos"])


def _obtener_club_del_usuario(db: Session, current_user: models.User) -> models.Club:
	club = get_club_by_owner(db, current_user.id)
	if club is None:
		raise HTTPException(
			status_code=status.HTTP_403_FORBIDDEN,
			detail="El usuario autenticado no posee un club registrado.",
		)
	return club


def _obtener_partido(db: Session, id_partido: int) -> models.Partido:
	partido = (
		db.query(models.Partido)
		.filter(models.Partido.id == id_partido)
		.first()
	)
	if partido is None:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail="El partido no existe.",
		)
	return partido


def _equipo_del_club(partido: models.Partido, id_club: int) -> int:
	if partido.id_club1 == id_club:
		return 0
	if partido.id_club2 == id_club:
		return 1
	raise HTTPException(
		status_code=status.HTTP_403_FORBIDDEN,
		detail="No tienes autoridad sobre este partido.",
	)


def _validar_jugador_del_club(
	db: Session,
	club: models.Club,
	id_jugador: int,
) -> models.Jugador:
	jugadores = obtener_jugadores(db, club, [id_jugador])
	if not jugadores:
		raise HTTPException(
			status_code=status.HTTP_403_FORBIDDEN,
			detail="El jugador no pertenece a tu club.",
		)
	return jugadores[0]


def _obtener_runtime(id_partido: int):
	partido_runtime = obtener_partido_en_memoria(id_partido)
	if partido_runtime is None:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail="El partido no está en curso.",
		)
	return partido_runtime


def _buscar_comportamiento(
	db: Session,
	club: models.Club,
	payload: schemas.CambiarComportamientoRequest,
) -> models.Comportamiento:
	if payload.id_comportamiento is None and not payload.nombre:
		raise HTTPException(
			status_code=status.HTTP_400_BAD_REQUEST,
			detail="Debes indicar id_comportamiento o nombre.",
		)

	if payload.id_comportamiento is not None:
		comportamiento = get_comportamiento_by_id(
			db,
			club.id,
			payload.id_comportamiento,
		)
	else:
		comportamiento = get_comportamiento_by_nombre(db, club.id, payload.nombre)

	if comportamiento is None:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail="El comportamiento no existe o no pertenece a tu club.",
		)
	return comportamiento


@router.post(
	"/{id_partido}/sustituciones",
	response_model=schemas.SustitucionResponse,
	status_code=status.HTTP_200_OK,
)
async def solicitar_sustitucion(
	id_partido: int,
	payload: schemas.SustitucionRequest,
	db: Session = Depends(get_db),
	current_user: models.User = Depends(get_user_jwt),
):
	club = _obtener_club_del_usuario(db, current_user)
	partido = _obtener_partido(db, id_partido)
	equipo = _equipo_del_club(partido, club.id)

	_validar_jugador_del_club(db, club, payload.id_jugador_sale)
	_validar_jugador_del_club(db, club, payload.id_jugador_entra)

	partido_runtime = _obtener_runtime(id_partido)
	tick_aplicacion = proxima_pausa(partido_runtime)
	if tick_aplicacion is None:
		raise HTTPException(
			status_code=status.HTTP_409_CONFLICT,
			detail="No quedan pausas disponibles en este partido.",
		)

	saliente = partido_runtime.estado.jugadores.get(payload.id_jugador_sale)
	if saliente is None or saliente.equipo != equipo:
		raise HTTPException(
			status_code=status.HTTP_400_BAD_REQUEST,
			detail="El jugador que sale no está en cancha para tu club.",
		)

	entrante = partido_runtime.jugadores.get(payload.id_jugador_entra)
	if entrante is None or entrante.equipo != equipo:
		raise HTTPException(
			status_code=status.HTTP_400_BAD_REQUEST,
			detail="El jugador que entra no pertenece a tu club en este partido.",
		)
	if payload.id_jugador_entra in partido_runtime.estado.jugadores:
		raise HTTPException(
			status_code=status.HTTP_400_BAD_REQUEST,
			detail="El jugador que entra ya está en cancha.",
		)
	if payload.id_jugador_entra not in partido_runtime.suplentes.get(equipo, []):
		raise HTTPException(
			status_code=status.HTTP_400_BAD_REQUEST,
			detail="El jugador que entra no está en el banco de suplentes.",
		)

	cambios_equipo = [] #cambios de ESE equipo
	for cambio in partido_runtime.cambios_pendientes:
		if cambio.equipo == equipo:
			cambios_equipo.append(cambio)
	for cambio in cambios_equipo:
		if (
			cambio.id_jugador_sale == payload.id_jugador_sale
			or cambio.id_jugador_entra == payload.id_jugador_entra
		):
			raise HTTPException(
				status_code=status.HTTP_409_CONFLICT,
				detail="Esa sustitución ya está encolada para la próxima pausa.",
			)

	if cambios_equipo:
		raise HTTPException(
			status_code=status.HTTP_409_CONFLICT,
			detail="Solo se permite una sustitución por pausa.",
		)

	partido_runtime.cambios_pendientes.append(
		Sustitucion(
			equipo=equipo,
			id_jugador_sale=payload.id_jugador_sale,
			id_jugador_entra=payload.id_jugador_entra,
		)
	)

	return schemas.SustitucionResponse(
		id_partido=id_partido,
		id_jugador_sale=payload.id_jugador_sale,
		id_jugador_entra=payload.id_jugador_entra,
		tick_aplicacion=tick_aplicacion,
		mensaje=f"Sustitución encolada para la pausa del tick {tick_aplicacion}.",
	)


@router.put(
	"/{id_partido}/jugadores/{id_jugador}/comportamiento",
	response_model=schemas.CambiarComportamientoResponse,
	status_code=status.HTTP_200_OK,
)
async def cambiar_comportamiento(
	id_partido: int,
	id_jugador: int,
	payload: schemas.CambiarComportamientoRequest,
	db: Session = Depends(get_db),
	current_user: models.User = Depends(get_user_jwt),
):
	club = _obtener_club_del_usuario(db, current_user)
	partido = _obtener_partido(db, id_partido)
	_equipo_del_club(partido, club.id)
	_validar_jugador_del_club(db, club, id_jugador)

	partido_runtime = _obtener_runtime(id_partido)
	if id_jugador not in partido_runtime.jugadores:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail="El jugador no participa de este partido.",
		)

	comportamiento = _buscar_comportamiento(db, club, payload)
	partido_runtime.scripts[id_jugador] = comportamiento.codigo_python

	return schemas.CambiarComportamientoResponse(
		id_partido=id_partido,
		id_jugador=id_jugador,
		id_comportamiento=comportamiento.id,
		nombre=comportamiento.nombre,
		mensaje="Comportamiento actualizado para el próximo tick.",
	)
