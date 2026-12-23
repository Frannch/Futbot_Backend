from random import Random

from fastapi import APIRouter, Depends, HTTPException, status , Response
from sqlalchemy.orm import Session
from starlette.responses import JSONResponse

from app import models, schemas
from app.api.deps import get_user_jwt
from app.database import get_db
from app.crud.club import get_club_by_owner
from app.crud.comportamientos import (
    get_all_comportamientos,
    get_comportamiento_by_id,
    get_comportamiento_by_nombre,
    comportamiento_en_liga_activa,
    crear_comportamiento,
    crear_comportamientos_default,
    crear_comportamiento,
    eliminar_comportamiento,
    comportamiento_en_uso
)
from motor.seguridad import validar_script
from motor.ciclo import avanzar_tick
from motor.constantes import CANCHA_ALTO, CANCHA_ANCHO
from motor.estado import Jugador, Partido, Pelota


TICKS_PREVIEW_COMPORTAMIENTO = 20


router = APIRouter(
	prefix="/api/comportamientos",
	tags=["Comportamientos"],
)

@router.post(
    "",
    response_model=schemas.comportamientoresponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": schemas.ErrorResponse, "description": "El script es inválido o usa algo no permitido."},
        403: {"model": schemas.ErrorResponse, "description": "El usuario no tiene un club."},
        409: {"model": schemas.ErrorResponse, "description": "Ya existe un comportamiento con ese nombre."},
    },
)
def crear_comportamiento_endpoint(
    datos: schemas.ComportamientoCreateRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt),
):
    club = get_club_by_owner(db, current_user.id)
    if club is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El usuario autenticado no tiene un club.",
        )

    if get_comportamiento_by_nombre(db, club.id, datos.name) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya tenés un comportamiento con ese nombre.",
        )

    motivo = validar_script(datos.script)
    if motivo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Script inválido: {motivo}.",
        )

    comportamiento = crear_comportamiento(db, club.id, datos.name, datos.script)
    return schemas.comportamientoresponse(
        id=comportamiento.id,
        name=comportamiento.nombre,
        script=comportamiento.codigo_python,
    )


@router.put(
    "/{nombre_comportamiento}",
    response_model=schemas.comportamientoresponse,
    status_code=status.HTTP_200_OK,
    responses={
        400: {"model": schemas.ErrorResponse, "description": "El script es invalido."},
        403: {"model": schemas.ErrorResponse, "description": "El usuario no tiene un club."},
        404: {"model": schemas.ErrorResponse, "description": "El comportamiento no existe."},
        409: {"model": schemas.ErrorResponse, "description": "En uso en una liga o nombre repetido."},
    },
)
def editar_comportamiento(
    nombre_comportamiento: str,
    datos: schemas.ComportamientoUpdateRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt),
):
    club = get_club_by_owner(db, current_user.id)
    if club is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El usuario autenticado no tiene un club.",
        )

    comportamiento = get_comportamiento_by_nombre(db, club.id, nombre_comportamiento)
    if comportamiento is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Comportamiento no existe",
        )

    if comportamiento_en_liga_activa(db, comportamiento.id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se puede editar: lo usa un jugador en una liga que todavía no terminó.",
        )

    # primero realizamos todas las validaciones
    if datos.name is not None and datos.name != comportamiento.nombre:
        if get_comportamiento_by_nombre(db, club.id, datos.name) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Ya tenés un comportamiento con ese nombre.",
            )

    if datos.script is not None:
        motivo = validar_script(datos.script)
        if motivo:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Script inválido: {motivo}.",
            )

    if datos.name is not None:
        comportamiento.nombre = datos.name
    if datos.script is not None:
        comportamiento.codigo_python = datos.script

    db.commit()
    db.refresh(comportamiento)

    return schemas.comportamientoresponse(
        id=comportamiento.id,
        name=comportamiento.nombre,
        script=comportamiento.codigo_python,
    )

@router.get(
    "", response_model=schemas.listacomportamientoresponse,status_code=status.HTTP_200_OK)
def list_comportamientos(db: Session = Depends(get_db),
	current_user: models.User = Depends(get_user_jwt),
):
    club = get_club_by_owner(db, current_user.id)
    if club is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El usuario autenticado no tiene un club.",
        )
    try:
        comportamientos = get_all_comportamientos(db, club.id)
        return {"comportamientos": comportamientos}
    except Exception:
        return JSONResponse(
            status_code=500,
            content={"error": "Error interno del servidor"},
        )

@router.get(
    "/{name}",
    response_model= schemas.comportamientoresponse,
    status_code = status.HTTP_200_OK,
    responses = {        
        403: {
            "model": schemas.ErrorResponse,
            "description": "El usuario no tiene un club."
        },
        404: {
            "model": schemas.ErrorResponse,
            "description": "El comportamiento no existe."
        },
        500: {
            "model": schemas.ErrorResponse,
            "description": "Error interno del servidor."
        }
    }
)
def detalles_comportamiento(name:str,db: Session = Depends(get_db),current_user: models.User = Depends(get_user_jwt)):
    try:
        club = get_club_by_owner(db,current_user.id)
        if club is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="El usuario autenticado no tiene un club.",
            )
        
        comportamiento = get_comportamiento_by_nombre(db,club.id,name)
        if comportamiento is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Comportamiento no existe"
            )

        return schemas.comportamientoresponse(
            id = comportamiento.id,
            name = comportamiento.nombre,
            script = comportamiento.codigo_python,
        )
    except HTTPException:
        raise

    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ocurrió un error interno del servidor."
        )

@router.delete(
    "/{nombre_comportamiento}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        403: {"model": schemas.ErrorResponse, "description": "El usuario no tiene un club."},
        404: {"model": schemas.ErrorResponse, "description": "El comportamiento no existe."},
        409: {"model": schemas.ErrorResponse, "description": "El comportamiento esta asignado a un jugador."},
    },
)
def borrar_comportamiento(
    nombre_comportamiento: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt),
):
    club = get_club_by_owner(db, current_user.id)
    if club is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El usuario autenticado no tiene un club.",
        )
  
    comportamiento = get_comportamiento_by_nombre(db, club.id, nombre_comportamiento)
    if comportamiento is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Comportamiento no existe",
        )

    if comportamiento_en_uso(db, comportamiento.id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se puede eliminar, el comportamiento esta asignado a un jugador que lo usa.",
        )

    eliminar_comportamiento(db, comportamiento)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

  
  
  
@router.post(
    "/{id_comportamiento}/probar",
    response_model=schemas.ComportamientoPreviewResponse,
    status_code=status.HTTP_200_OK,
    responses={
        400: {"model": schemas.ErrorResponse, "description": "El script guardado no es válido."},
        403: {"model": schemas.ErrorResponse, "description": "El usuario no tiene un club."},
        404: {"model": schemas.ErrorResponse, "description": "El comportamiento no existe en el club del usuario."},
    },
)
async def probar_comportamiento(
    id_comportamiento: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt),
):
    """Simula unos ticks aislados con un jugador estándar y la pelota en el centro."""
    club = get_club_by_owner(db, current_user.id)
    if club is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El usuario autenticado no tiene un club.",
        )

    comportamiento = get_comportamiento_by_id(db, club.id, id_comportamiento)
    if comportamiento is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Comportamiento no existe en tu club.",
        )

    motivo = validar_script(comportamiento.codigo_python)
    if motivo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Script inválido: {motivo}.",
        )

    jugador = Jugador(
        id=1,
        equipo=0,
        # Junto a la pelota para que el script pueda probar pases desde el inicio.
        x=CANCHA_ANCHO / 2 - 1.0,
        y=CANCHA_ALTO / 2,
        speed=60,
        strength=60,
        power=60,
        agility=60,
        control=60,
    )
    companero = Jugador(
        id=2,
        equipo=0,
        x=CANCHA_ANCHO / 2 + 5.0,
        y=CANCHA_ALTO / 2,
        speed=60,
        strength=60,
        power=60,
        agility=60,
        control=60,
    )
    partido = Partido(
        tick=0,
        ticks_totales=TICKS_PREVIEW_COMPORTAMIENTO,
        jugadores={jugador.id: jugador, companero.id: companero},
        pelota=Pelota(CANCHA_ANCHO / 2, CANCHA_ALTO / 2, 0.0, 0.0),
        marcador=[0, 0],
        posiciones_iniciales={
            jugador.id: (jugador.x, jugador.y),
            companero.id: (companero.x, companero.y),
        },
    )
    scripts = {jugador.id: comportamiento.codigo_python}
    rng = Random(id_comportamiento)
    frames = []

    for _ in range(TICKS_PREVIEW_COMPORTAMIENTO + 1):
        jugador_actual = partido.jugadores[jugador.id]
        frames.append(
            schemas.PreviewEstado(
                tick=partido.tick,
                jugador=schemas.PreviewPunto(x=jugador_actual.x, y=jugador_actual.y),
                companero=schemas.PreviewPunto(
                    x=partido.jugadores[companero.id].x,
                    y=partido.jugadores[companero.id].y,
                ),
                pelota=schemas.PreviewPunto(x=partido.pelota.x, y=partido.pelota.y),
            )
        )
        if partido.tick < TICKS_PREVIEW_COMPORTAMIENTO:
            partido = avanzar_tick(partido, scripts, rng)

    return schemas.ComportamientoPreviewResponse(
        ancho_cancha=CANCHA_ANCHO,
        alto_cancha=CANCHA_ALTO,
        ticks=TICKS_PREVIEW_COMPORTAMIENTO,
        frames=frames,
    )
