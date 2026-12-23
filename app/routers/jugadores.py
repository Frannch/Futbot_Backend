from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import models, schemas
from app.api.deps import get_user_jwt
from app.database import get_db


router = APIRouter(
	prefix="/api/jugadores",
	tags=["Jugadores"],
)


@router.post(
	"",
	response_model=schemas.PlayerCreateResponse,
	status_code=status.HTTP_201_CREATED,
)
def crear_jugador(
	player_data: schemas.PlayerCreateRequest,
	db: Session = Depends(get_db),
	current_user: models.User = Depends(get_user_jwt),
):
	total_stats = (
		player_data.speed
		+ player_data.strength
		+ player_data.power
		+ player_data.agility
		+ player_data.control
	)
	if total_stats != 300:
		raise HTTPException(
			status_code=status.HTTP_400_BAD_REQUEST,
			detail=f"Las estadísticas deben sumar 300; suman {total_stats}.",
		)

	club = (
		db.query(models.Club)
		.filter(models.Club.owner_id == current_user.id)
		.first()
	)
	if club is None:
		raise HTTPException(
			status_code=status.HTTP_403_FORBIDDEN,
			detail="El usuario autenticado no tiene un club.",
		)

	jugador_existente = (
		db.query(models.Jugador)
		.filter(
			models.Jugador.name == player_data.name,
			models.Jugador.club_id == club.id,
		)
		.first()
	)
	if jugador_existente is not None:
		raise HTTPException(
			status_code=status.HTTP_409_CONFLICT,
			detail="Ya existe un jugador con ese nombre en tu club.",
		)

	nuevo_jugador = models.Jugador(
		name=player_data.name,
		speed=player_data.speed,
		strength=player_data.strength,
		power=player_data.power,
		agility=player_data.agility,
		control=player_data.control,
		club_id=club.id,
	)
	db.add(nuevo_jugador)
	db.commit()

	db.refresh(nuevo_jugador)
	return schemas.PlayerCreateResponse(
		id=nuevo_jugador.id,
		name=nuevo_jugador.name,
		created=True,
	)

@router.get(
    "",
    response_model=list[schemas.PlayerResponse],  # Ajusta al nombre de tu schema de respuesta de jugador
    status_code=status.HTTP_200_OK,
)
def listar_jugadores_mi_club(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt),
):
    club = (
        db.query(models.Club)
        .filter(models.Club.owner_id == current_user.id)
        .first()
    )
    if club is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El usuario autenticado no tiene un club.",
        )

    jugadores = (
        db.query(models.Jugador)
        .filter(models.Jugador.club_id == club.id)
        .all()
    )
    return jugadores