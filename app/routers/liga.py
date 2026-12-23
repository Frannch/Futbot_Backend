from app import models, schemas
from app.database import get_db
import logging
from fastapi import APIRouter, Depends, HTTPException, status
from pwdlib import PasswordHash
from pwdlib.hashers.bcrypt import BcryptHasher
from sqlalchemy import func
from sqlalchemy.orm import Session
from fastapi import Query
from app.auth.jwt import get_user_jwt, verificar_password
from app.routers.user import hash_password
from app.crud.club import get_club_by_owner
from app.websoket.ligas import emitir_inscripcion_liga, emitir_desinscripcion_liga, emitir_inicio_liga
from app.ejecutor_liga import programar_ejecucion_liga


from app.websoket.ws_ligas import (
    emitir_liga_creada,
    emitir_cambio_ocupacion,
    emitir_liga_no_disponible,
    emitir_clubes_liga,
)
from app.crud.liga import (
    calcular_tabla_posiciones,
    count_spots,
    crear_detalles_convocatoria_liga,
    crear_fixture_liga,
    get_convocatoria_by_id,
    get_league_by_id,
    get_pending_leagues,
    obtener_clubes_serializados_por_liga,
    obtener_fixture_liga,
    obtener_convocatorias_por_id_liga,get_convocatoria_con_detalles, serializar_alineacion_liga
)


from sqlalchemy import func

pwd_context = PasswordHash((BcryptHasher(),))

router = APIRouter(
    prefix="/api/ligas",
    tags=["Ligas"],
)
logger = logging.getLogger(__name__)
@router.post(
    "/",
    response_model=schemas.LigaResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": schemas.ErrorLigaResponse, "description": "convocatoria invalida,fuera del rango permitido esta fuera del rango"},
        401: {"model": schemas.ErrorLigaResponse, "description": "No autorizado (JWT inválido)"},
        409: {"model": schemas.ErrorLigaResponse, "description": "Nombre ya creado"}
    }
)
async def crear_liga_con_convocatoria(
    payload: schemas.LigaCreate, 
    db: Session = Depends(get_db), 
    current_user: models.User = Depends(get_user_jwt)
):
    try:
        user_club = db.query(models.Club).filter(models.Club.owner_id == current_user.id).first()
        if not user_club:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No se encontró un club asociado a este usuario."
            )
        existing_user_club_liga = db.query(models.Ligas).filter(models.Ligas.name == payload.name).first()


        if (existing_user_club_liga) : 
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="El nombre de la liga ya está en uso"
            )            

        if payload.password and payload.password.strip():
            tipo_liga = "privada"
            password_hashed = hash_password(payload.password)
        else:
            tipo_liga = "publica"
            password_hashed = None

        nueva_liga = models.Ligas(
            name=payload.name,
            tipo = tipo_liga,
            password_hash=password_hashed,
            duracion_partido=payload.duracion_partido,
            cantidad_equipos=payload.cantidad_equipos,
            estado="espera",
            id_club_creador=user_club.id,
            con_penales=payload.con_penales,
        )
        db.add(nueva_liga)
        db.flush()  # Genera el nueva_liga.id_liga sin cerrar la transacción

        nueva_convocatoria = models.Convocatoria(
            id_liga=nueva_liga.id,
            id_club=user_club.id,
            formacion_tactica=payload.formacion_tactica,
        )
        db.add(nueva_convocatoria)
        db.flush() 

        detalles_a_crear = crear_detalles_convocatoria_liga(
            db,
            nueva_convocatoria.id,
            user_club.id,
            payload.jugadores_convocados,
        )
        db.add_all(detalles_a_crear)

        db.commit()
        db.refresh(nueva_liga)
        await emitir_liga_creada(db, nueva_liga)
        return schemas.LigaResponse(
            id_liga=nueva_liga.id,
            owner_id=nueva_liga.id_club_creador,
            lista_clubes_participantes = [
                    schemas.ClubBase(
                        name = user_club.name,
                        photo = user_club.photo
                    )
                ] 
        )

    except HTTPException:
        db.rollback()
        raise 
    except Exception:
        db.rollback()
        logger.exception("Error al crear la liga %s", payload.name)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error inesperado"
        )


@router.post(
    "/{id_liga}/unirse",
    response_model=schemas.LigaJoinResponse,
    status_code=status.HTTP_200_OK,
    responses={
        401: {"description": "Contraseña incorrecta para una liga privada"},
        403: {"description": "La liga no tiene cupos disponibles"},
        404: {"description": "La liga no existe"},
        409: {"description": "La liga ya no está en espera o el club ya está inscripto"},
    },
)
async def unirse_a_liga(
    id_liga: int,
    payload: schemas.LigaJoinRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt),
):
    try:
        # SQLite no implementa SELECT ... FOR UPDATE. Esta escritura sin cambio
        # adquiere su bloqueo de escritor en los demás motores también bloquea
        # la fila hasta el commit. Así la lectura de cupos y el alta quedan serializadas.
        db.query(models.Ligas).filter(models.Ligas.id == id_liga).update(
            {models.Ligas.estado: models.Ligas.estado},
            synchronize_session=False,
        )
        liga = (
            db.query(models.Ligas)
            .filter(models.Ligas.id == id_liga)
            .with_for_update()
            .first()
        )
        if liga is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="La liga no existe.",
            )

        if liga.estado != "espera":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="La liga ya no está en estado de espera.",
            )

        cupos_ocupados = (
            db.query(func.count(models.Convocatoria.id))
            .filter(models.Convocatoria.id_liga == liga.id)
            .scalar()
            or 0
        )
        if cupos_ocupados >= liga.cantidad_equipos:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="La liga está completa.",
            )

        if liga.tipo == "privada" and (
            payload.contrasenia is None
            or payload.contrasenia.strip() == ""
            or liga.password_hash is None
            or liga.password_hash == ""
            or not verificar_password(payload.contrasenia, liga.password_hash)
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="La contraseña de la liga es incorrecta.",
            )

        club = get_club_by_owner(db, current_user.id)
        if club is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El usuario autenticado no posee un club registrado.",
            )

        ya_inscripto = (
            db.query(models.Convocatoria.id)
            .filter(
                models.Convocatoria.id_liga == liga.id,
                models.Convocatoria.id_club == club.id,
            )
            .first()
        )
        if ya_inscripto is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="El club ya está inscripto en esta liga.",
            )

        convocatoria = models.Convocatoria(
            id_liga=liga.id,
            id_club=club.id,
            formacion_tactica=payload.formacion_tactica,
        )
        db.add(convocatoria)
        db.flush()

        detalles = crear_detalles_convocatoria_liga(
            db,
            convocatoria.id,
            club.id,
            payload.jugadores_convocados,
        )
        db.add_all(detalles)
        db.flush()

        cupos_ocupados += 1

        jugadores_convocados = []
        for detalle in detalles:
            jugadores_convocados.append(
                schemas.DetalleConvocatoriaResponse(
                    id_detalle=detalle.id,
                    id_jugador=detalle.id_jugador,
                    rol=detalle.rol,
                    id_comportamiento=detalle.id_comportamiento,
                )
            )

        response = schemas.LigaJoinResponse(
            id_liga=liga.id,
            id_club=club.id,
            nombre_club=club.name,
            formacion_tactica=convocatoria.formacion_tactica,
            jugadores_convocados=jugadores_convocados,
        )

        # El frontend debe abrir el WebSocket de esta liga; el endpoint WebSocket
        # del backend registra esa conexión con manager.connect_leagues(..., liga_id=liga.id).
        # Este POST solo emite el aviso a los sockets que ya estén registrados.
        
        lista_clubes_participante = obtener_clubes_serializados_por_liga(db,id_liga)
        
        db.commit()

        await emitir_inscripcion_liga(
            id_liga=liga.id,
            cupos_ocupados=cupos_ocupados,
            liga_completa=cupos_ocupados >= liga.cantidad_equipos,
            lista_liga = lista_clubes_participante,
        )
        await emitir_cambio_ocupacion(db, id_liga)
        await emitir_clubes_liga(db, id_liga)
        return response
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error inesperado",
        ) from e

@router.get(
    "/{id_liga}/alineacion",
    response_model=schemas.AlineacionLigaResponse,
    status_code=status.HTTP_200_OK,
)
def consultar_alineacion_liga(
    id_liga: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt),
):
    if get_league_by_id(db, id_liga) is None:
        raise HTTPException(status_code=404, detail="La liga no existe.")

    club = get_club_by_owner(db, current_user.id)
    if club is None:
        raise HTTPException(status_code=403, detail="El usuario no tiene un club.")

    convocatoria = get_convocatoria_con_detalles(db, club.id, id_liga)
    if convocatoria is None:
        raise HTTPException(status_code=403, detail="Tu club no participa en esta liga.")
    return serializar_alineacion_liga(convocatoria)


@router.put(
    "/{id_liga}/alineacion",
    response_model=schemas.AlineacionLigaResponse,
    status_code=status.HTTP_200_OK,
)
def actualizar_alineacion_liga(
    id_liga: int,
    payload: schemas.ConvocatoriaCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt),
):
    if get_league_by_id(db, id_liga) is None:
        raise HTTPException(status_code=404, detail="La liga no existe.")

    club = get_club_by_owner(db, current_user.id)
    if club is None:
        raise HTTPException(status_code=403, detail="El usuario no tiene un club.")

    convocatoria = get_convocatoria_con_detalles(db, club.id, id_liga)
    if convocatoria is None:
        raise HTTPException(status_code=403, detail="Tu club no participa en esta liga.")

    try:
        detalles = crear_detalles_convocatoria_liga(
            db,
            convocatoria.id,
            club.id,
            payload.jugadores_convocados,
        )
        convocatoria.formacion_tactica = payload.formacion_tactica
        convocatoria.detalles.clear()
        db.flush()
        convocatoria.detalles.extend(detalles)
        db.add_all(detalles)
        db.commit()
        actualizada = get_convocatoria_con_detalles(db, club.id, id_liga)
        return serializar_alineacion_liga(actualizada)
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No se pudo actualizar la alineación.",
        ) from e


@router.get(
    "",
    response_model=schemas.ListaLigaResponse,
    status_code=status.HTTP_200_OK,
)
def listar_ligas(
    limit: int = Query(20, ge=1, le=20),
    skip: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt),
):
        user_club = get_club_by_owner(db,current_user.id)
        if not user_club:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="El usuario autenticado no posee un club registrado.",
            )

        ligues_db = get_pending_leagues(db,skip,limit)

        ligues_list = [
            schemas.LigaItem(
                id=liga.id,
                name=liga.name,
                duracion_partido=liga.duracion_partido,
                maxima_cantidad_clubes=liga.cantidad_equipos,
                cantidad_de_equipos_insc=equipos_inscriptos,
                tipo=liga.tipo,
            )
            for liga, equipos_inscriptos in ligues_db
        ]

        return schemas.ListaLigaResponse(lista_liga=ligues_list)

@router.get(
    "/{id_liga}/lobby",
    response_model=schemas.Lobby_Liga,
    status_code=status.HTTP_200_OK,
)
def ver_lobby_liga(
    id_liga: int, 
    current_user: models.User = Depends(get_user_jwt),
    db: Session = Depends(get_db)
):
    club = get_club_by_owner(db, current_user.id)
    if not club:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail="Debes tener un club para acceder al lobby de la liga"
        )
    
    liga = get_league_by_id(db, id_liga)
    if not liga:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="La liga no existe")
        
    if liga.estado != "iniciada":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La liga debe estar en estado iniciado")
        
    cupos_ocupados = count_spots(db, id_liga)
    
    datos_liga = schemas.LigaItem(
        id=liga.id,
        name=liga.name,
        duracion_partido=liga.duracion_partido,
        maxima_cantidad_clubes=liga.cantidad_equipos,
        cantidad_de_equipos_insc=cupos_ocupados,
        tipo=liga.tipo
    )
    
    tablas_posiciones = calcular_tabla_posiciones(db, id_liga)
    fixture = obtener_fixture_liga(db, id_liga, cupos_ocupados)
    
    return schemas.Lobby_Liga(
        Datos=datos_liga,
        fixture=fixture,
        tablas_posiciones=tablas_posiciones
    )

@router.put(
    "/{id_liga}/iniciar",
    status_code=status.HTTP_200_OK,
)
async def iniciar_liga(
    id_liga: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt)
):
    liga: models.Ligas | None = get_league_by_id(db, id_liga)
    if not liga:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="La liga que buscas iniciar no existe."
        )

    if liga.estado != "espera":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La liga ya se encuentra iniciada o finalizada."
        )

    club_user = get_club_by_owner(db, current_user.id)
    if not club_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="El usuario autenticado no posee ningún club registrado."
        )

    if liga.id_club_creador != club_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo el club creador de la liga puede iniciarla."
        )

    inscripcion = get_convocatoria_by_id(db, club_user.id, id_liga)
    if not inscripcion:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El club creador debe estar inscripto en la liga para poder iniciarla."
        )

    clubes_inscriptos = (
        db.query(models.Convocatoria.id_club)
        .filter(models.Convocatoria.id_liga == id_liga)
        .all()
    )
    clubes_ids = [c[0] for c in clubes_inscriptos]
    cantidad_actual = len(clubes_ids)

    if cantidad_actual < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"La liga debe tener más de 3 integrantes para iniciar. Actuales: {cantidad_actual}."
        )

    if cantidad_actual > liga.cantidad_equipos:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"La liga excede el número máximo de integrantes ({liga.cantidad_equipos})."
        )

    try:
        liga.estado = "iniciada"
        
        crear_fixture_liga(db, id_liga, clubes_ids)
        
        db.commit()

        # La liga y su fixture ya están persistidos; la simulación vive en background.
        programar_ejecucion_liga(id_liga)

        # La liga sigue listada para que los participantes puedan abrir el lobby.
        await emitir_inicio_liga(id_liga)
        
        return {"mensaje": "Liga iniciada correctamente", "id_liga": id_liga}

    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ocurrió un error inesperado al intentar iniciar la liga."
        )

@router.put(
    "/{id_liga}/{id_usuario}",
    status_code=status.HTTP_200_OK,
)
async def abandonar_liga(
    id_liga : int,
    id_usuario : int,
    db: Session = Depends(get_db), 
    current_user: models.User = Depends(get_user_jwt)
):
    try:
        # veo si el id del usuario que pide irse es igual al del jwt
        validar_usuarios = id_usuario == current_user.id
        if not validar_usuarios:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No tienes permisos para realizar esta acción en nombre de otro usuario.",
            )    
        
        #veo si el usuario tiene club
        club_usuario = get_club_by_owner(db,id_usuario)
        if not club_usuario:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="El usuario autenticado no posee ningún club registrado.",
            )  

        liga = get_league_by_id(db,id_liga)
        if not liga:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="La liga especificada no existe.",
            )  
        if liga.estado == "iniciada":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No es posible abandonar la liga porque ya se encuentra en juego.",
            )

        ver_si_es_club_creador = club_usuario.id == liga.id_club_creador
        if ver_si_es_club_creador:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El creador de la liga no puede abandonarla. Debes eliminarla o transferir la administración.",
            )

        convocatoria_del_club_en_liga = get_convocatoria_by_id(db,club_usuario.id,id_liga)
        if not convocatoria_del_club_en_liga:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="El club no se encuentra inscrito en esta liga.",
            )
        # Se borra la convocatoria Y los 6 detalles automáticos gracias a los models
        db.delete(convocatoria_del_club_en_liga)
        db.flush()

        clubes_actuales = obtener_clubes_serializados_por_liga(db,id_liga)
        cupos_ocupados = len(clubes_actuales)
        estaba_completa = (cupos_ocupados + 1) >= liga.cantidad_equipos
        
        db.commit()

        await emitir_desinscripcion_liga(
            id_liga=id_liga,
            cupos_ocupados=cupos_ocupados,
            estaba_completa=estaba_completa,
            lista_liga=clubes_actuales,
        )
        await emitir_cambio_ocupacion(db, id_liga, por_abandono=True)
        await emitir_clubes_liga(db, id_liga)
        return {"message": "Eliminado correctamente"}

    except HTTPException:
        db.rollback()
        raise 
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ocurrió un error inesperado al procesar la solicitud."
        )

@router.delete(
    "/{id_liga}",
    status_code=status.HTTP_200_OK,
    responses={
        400: {"model": schemas.ErrorLigaResponse, "description": "La liga ya comenzó o finalizó"},
        401: {"model": schemas.ErrorLigaResponse, "description": "No autorizado (JWT inválido)"},
        403: {"model": schemas.ErrorLigaResponse, "description": "No tienes permisos para eliminar esta liga"},
        404: {"model": schemas.ErrorLigaResponse, "description": "La liga o el club no existen"},
    },
)
async def cancelar_liga(
    id_liga: int,
    db: Session = Depends(get_db), 
    current_user: models.User = Depends(get_user_jwt)   
):
    try:
        club_user = get_club_by_owner(db, current_user.id)
        if not club_user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="El usuario autenticado no posee ningún club registrado.",
            )

        liga = get_league_by_id(db, id_liga)
        if not liga:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="La liga especificada no existe.",
            )

        if liga.id_club_creador != club_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No tienes permisos para cancelar o eliminar esta liga.",
            )

        if liga.estado != "espera":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No se puede cancelar una liga que ya ha comenzado o finalizado.",
            )

        # los detalles de cada convocatoria se eliminan en cascada automáticamente por el modelo
        convocatorias = obtener_convocatorias_por_id_liga(db,id_liga)
        for convocatoria in convocatorias:
            db.delete(convocatoria)

        db.delete(liga)
        db.commit()

        await emitir_liga_no_disponible(id_liga, "eliminada")

        return {"message": "Liga eliminada correctamente", "id_liga": id_liga}

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ocurrió un error inesperado al procesar la solicitud.",
        ) from e
    