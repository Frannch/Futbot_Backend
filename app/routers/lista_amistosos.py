from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session,joinedload

from app import models, schemas
from app.auth.jwt import get_user_jwt
from app.database import get_db
from app.crud.amistosos import comprobar_rival,esta_expirada,obtener_jugadores,obtener_comportamiento
from app.crud.club import get_club_by_owner
from app.websoket.partido import crear_partido_amistoso, lanzar_partido_amistoso

from app.websoket.ws_manager import manager

#asumo tiempo naive
router = APIRouter(prefix="/api/amistosos/solicitudes", tags=["solicitudes Amistosos"])


@router.get(
    "/",
    response_model=schemas.ListaAmistososPendientesResponse,
    status_code=status.HTTP_200_OK,
)
def listar_amistosos_pendientes(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt),
):
    try:
        club_user = (
            db.query(models.Club)
            .filter(models.Club.owner_id == current_user.id)
            .first()
        )
        if not club_user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="El usuario autenticado no posee un club registrado.",
            )

        ahora = datetime.now(timezone.utc).replace(tzinfo=None)

        amistosos = (
            db.query(models.SolicitudAmistoso)
            .filter(
                models.SolicitudAmistoso.id_club_rival == club_user.id,
                models.SolicitudAmistoso.estado == models.EstadoSolicitudEnum.PENDIENTE,
                models.SolicitudAmistoso.fecha_expiracion >= ahora,
            )
            .all()
        )
        partidos_mapeados = [
            schemas.AmistososPendientesResponse(
                id_solicitud=a.id,
                id_club_retador=a.club_retador.id,
                nombre_club_retador=a.club_retador.name,
                avatar = a.club_retador.photo,
                tiempo_restante=max(0, int((a.fecha_expiracion - ahora).total_seconds())),
            )
            for a in amistosos
        ]

        return {"lista_amistosos": partidos_mapeados}

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error inesperado al listar las solicitudes de amistosos.",
        )

################################################################

@router.post(
    "/{id_solicitud}/rechazar",
    response_model=schemas.SolicitarAmistosoResponse,
    status_code=status.HTTP_200_OK,
)
async def rechazar_peticion(
    id_solicitud : int,
    db: Session= Depends(get_db),
    current_user: models.User = Depends(get_user_jwt) 

):
    try:
        club_user = get_club_by_owner(db,current_user.id)
        if not club_user:
            raise HTTPException (
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No se encontró un club asociado a este usuario."
            )
        
        usuario_es_retado = comprobar_rival(db,club_user.id,id_solicitud)
        if not usuario_es_retado:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Este reto no es digno para que lo respondas o no esta pendiente"
            ) 

        if esta_expirada(usuario_es_retado):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Este reto ya se termino"
            ) 

        usuario_es_retado.estado = models.EstadoSolicitudEnum.RECHAZADO
        db.commit()
        
        retador_owner_id = usuario_es_retado.club_retador.owner_id
        evento_ws = {
            "action": "SOLICITUD_RECHAZADA",
            "data": {
                "id_solicitud": id_solicitud,
                "id_club_rival": club_user.id,
                "nombre_club_rival": club_user.name,
            },
            "evento": "desafio_rechazado",
            "mensaje": "El club rival rechazó tu desafío.",
        }
        await manager.send_personal_message(evento_ws, user_id=retador_owner_id)


        return schemas.SolicitarAmistosoResponse(
            id_solicitud_amistoso= id_solicitud,
            mensaje = "Se rechazo con exito"
        )
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error inesperado"
        )

##############################################################################


@router.post(
    "/{id_solicitud}/aceptar",
    response_model=schemas.PartidoAmistosoResponse,
    status_code=status.HTTP_200_OK,
)

async def aceptar_peticion(
    id_solicitud: int,
    payload: schemas.SolicitarAmistosoRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt),       
):
    try:
        club_user = get_club_by_owner(db,current_user.id)
        if not club_user:
            raise HTTPException (
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No se encontró un club asociado a este usuario."
            )

        peticion = comprobar_rival(db,club_user.id,id_solicitud)
        if not peticion:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Este reto no es digno para que lo respondas"
            )

        if not peticion.convocatorias:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La solicitud no tiene una convocatoria válida.",
            )

        if esta_expirada(peticion):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Este reto ya se termino",
            ) 

        peticion.estado = models.EstadoSolicitudEnum.ACEPTADO
        db.flush()

        convocados = payload.jugadores_convocados

        if len(convocados) != 6:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "error": "No cumple con los requisitos mínimos de convocatoria, porque falta un jugador, la formación o un comportamiento requerido, o el jugador titular indicado no está disponible en cancha"
                },
            )

        titulares = 0
        suplentes = 0
        for c in convocados:
            if c.rol == schemas.RolConvocadoEnum.TITULAR:
                if c.comportamiento is None:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail={
                            "error": "No cumple con los requisitos mínimos de convocatoria, porque falta un jugador, la formación o un comportamiento requerido, o el jugador titular indicado no está disponible en cancha"
                        },
                    )        
                titulares += 1
            if c.rol == schemas.RolConvocadoEnum.SUPLENTE:
                if c.comportamiento is not None:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail={
                            "error": "No cumple con los requisitos mínimos de convocatoria, porque falta un jugador, la formación o un comportamiento requerido, o el jugador titular indicado no está disponible en cancha"
                        },
                    )
                suplentes += 1                
            
        if titulares != 3 or suplentes != 3:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "error": "No cumple con los requisitos mínimos de convocatoria, faltan titulares o suplentes"
                },
            )

        ids_jugadores_req = [j.id_jugador for j in convocados]
        if len(ids_jugadores_req) != len(set(ids_jugadores_req)):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "error": "Se enviaron jugadores duplicados."
                },
            )

        jugadores_db = obtener_jugadores(db,club_user,ids_jugadores_req)

        if len(jugadores_db) != 6:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "error": "No cumple con los requisitos mínimos de convocatoria, porque falta un jugador, la formación o un comportamiento requerido, o el jugador titular indicado no está disponible en cancha"
                },
            )

        nombres_comportamiento_req = list(
            set(j.comportamiento for j in convocados if j.comportamiento is not None)
        )
        comportamientos_db = obtener_comportamiento(db,club_user,nombres_comportamiento_req)

        mapa_comportamientos = {c.nombre: c.id for c in comportamientos_db}
        
        for c_nombre in nombres_comportamiento_req:
            if c_nombre not in mapa_comportamientos:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={"error": f"El comportamiento '{c_nombre}' no existe o no pertenece a tu club."}
                )

        convocatoria_retador = peticion.convocatorias[0]
        nueva_convocatoria = models.ConvocatoriaDelAmistoso(
            solicitud_id = id_solicitud,
            id_club = club_user.id,
            formacion_tactica = payload.formacion_tactica,
        )

        db.add(nueva_convocatoria)
        db.flush()

        jugadores_por_id = {jugador.id: jugador for jugador in jugadores_db}
        comportamientos_por_nombre = {item.nombre: item for item in comportamientos_db}
        convocados_equipo_1 = []
        for item in convocados:
            
            comp_id = mapa_comportamientos.get(item.comportamiento) if item.comportamiento else None
            convocado = models.ConvocadoAmistoso(
                convocatoria_id = nueva_convocatoria.id,
                jugador_id=item.id_jugador,
                rol=models.RolConvocadoEnum(item.rol.strip().lower()),
                comportamiento_id=comp_id,
                jugador=jugadores_por_id[item.id_jugador],
                comportamiento=comportamientos_por_nombre.get(item.comportamiento),
            )
            db.add(convocado)
            convocados_equipo_1.append(convocado)
            
        db.flush()

        partido_a_comenzar = models.Partido(
            id_solicitud = id_solicitud,
            id_liga=None,
            id_club1 = peticion.id_club_retador,
            id_club2 = peticion.id_club_rival,
            tipo = models.TipoPartidoEnum.AMISTOSO,
            estado = models.EstadoPartidoEnum.INICIADO,
            goles_club1 = 0,
            goles_club2 = 0,
        )
        db.add(partido_a_comenzar)
        db.flush()

        partido_runtime = crear_partido_amistoso(
            id_solicitud=id_solicitud,
            convocados_equipo_0=convocatoria_retador.jugadores_convocados,
            convocados_equipo_1=convocados_equipo_1,
            formacion_equipo_0=convocatoria_retador.formacion_tactica,
            formacion_equipo_1=nueva_convocatoria.formacion_tactica,
            id_partido=partido_a_comenzar.id,
        )

        convocados_eq0_schema = [
            schemas.ConvocadoItem(
                id_jugador=c.jugador_id,
                rol=c.rol,
                comportamiento=c.comportamiento.nombre if c.comportamiento else None, # Extraemos el texto del nombre
            )
            for c in convocatoria_retador.jugadores_convocados
        ]

        db.commit()

        await manager.send_personal_message(
            {
                "evento": "desafio_aceptado",
                "id_partido": partido_a_comenzar.id,
                "equipo_retador" : peticion.club_retador.name,
                "equipo retado" : club_user.name,
                "mensaje": "¡Tu desafío fue aceptado! Haz clic para entrar al partido.",
            },
            user_id=peticion.club_retador.owner_id,
        )

        lanzar_partido_amistoso(
            partido_runtime,
            (peticion.club_retador.owner_id, peticion.club_rival.owner_id),
        )

        return schemas.PartidoAmistosoResponse(
            id_solicitud=id_solicitud,
            id_partido= partido_a_comenzar.id,
            formacion_equipo_0=convocatoria_retador.formacion_tactica,
            formacion_equipo_1=nueva_convocatoria.formacion_tactica,
            convocados_equipo_0=convocados_eq0_schema,
            convocados_equipo_1=payload.jugadores_convocados,
        )

    except HTTPException:
        db.rollback()
        raise 
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error inesperado"
        )