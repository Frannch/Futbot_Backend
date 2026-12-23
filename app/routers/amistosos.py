from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import models, schemas
from app.auth.jwt import get_user_jwt
from app.database import get_db

from app.websoket.ws_manager import manager

router = APIRouter(prefix="/api", tags=["Amistosos"])


@router.post(
    "/clubes/{id_club_rival}/amistosos/solicitar",
    response_model=schemas.SolicitarAmistosoResponse,
    status_code=status.HTTP_200_OK,
)
async def solicitar_amistoso(
    id_club_rival: int,
    payload: schemas.SolicitarAmistosoRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt),
):
    try:
        club_retador = (
            db.query(models.Club)
            .filter(models.Club.owner_id == current_user.id)
            .first()
        )

        if not club_retador:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El usuario autenticado no posee un club registrado.",
            )

        # -------------------------------------------------------------
        # 2. VALIDACIÓN DEL CLUB RIVAL 
        # -------------------------------------------------------------
        club_rival = (
            db.query(models.Club).filter(models.Club.id == id_club_rival).first()
        )
        if not club_rival:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "error": "El club rival seleccionado ya no existe o no fue encontrado en la base de datos"
                },
            )

        # Validar que el club rival tenga al menos 6 jugadores para poder jugar
        jugadores_rival_count = (
            db.query(models.Jugador)
            .filter(models.Jugador.club_id == id_club_rival)
            .count()
        )
        if jugadores_rival_count < 6:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El club rival no cumple con los requisitos mínimos de convocatoria",
            )

        # -------------------------------------------------------------
        # 3. VALIDACIÓN DE LA CONVOCATORIA (ESTRUCTURA DE 6 JUGADORES)
        # -------------------------------------------------------------
        convocados = payload.jugadores_convocados

        # Exactamente 6 jugadores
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

        # Validar IDs de jugadores duplicados en la lista
        ids_jugadores_req = [j.id_jugador for j in convocados]
        if len(ids_jugadores_req) != len(set(ids_jugadores_req)):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "error": "Se enviaron jugadores duplicados."
                },
            )

        # -------------------------------------------------------------
        # 4. VALIDACIÓN DE EXISTENCIA EN BD (JUGADORES Y COMPORTAMIENTOS)
        # -------------------------------------------------------------
        # Verificar que los 6 jugadores pertenezcan al club retador
        jugadores_db = (
            db.query(models.Jugador)
            .filter(
                models.Jugador.id.in_(ids_jugadores_req),
                models.Jugador.club_id == club_retador.id,
            )
            .all()
        )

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
        comportamientos_db = (
            db.query(models.Comportamiento)
            .filter(
                models.Comportamiento.nombre.in_(nombres_comportamiento_req),
                models.Comportamiento.club_id == club_retador.id,
            )
            .all()
        )

        mapa_comportamientos = {c.nombre: c.id for c in comportamientos_db}

        for c_nombre in nombres_comportamiento_req:
            if c_nombre not in mapa_comportamientos:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={"error": f"El comportamiento '{c_nombre}' no existe o no pertenece a tu club."}
                )

        ahora = datetime.now(timezone.utc)
        expiracion = ahora + timedelta(minutes=5)

        nueva_solicitud = models.SolicitudAmistoso(
            id_club_retador=club_retador.id,
            id_club_rival=id_club_rival,
            estado=models.EstadoSolicitudEnum.PENDIENTE,
            fecha_creacion=ahora,
            fecha_expiracion=expiracion,
        )
        db.add(nueva_solicitud)
        db.flush()

        nueva_convocatoria = models.ConvocatoriaDelAmistoso(
            solicitud_id = nueva_solicitud.id,
            id_club = club_retador.id,
            formacion_tactica = payload.formacion_tactica
        )
        db.add(nueva_convocatoria)
        db.flush()

        for item in convocados:
            comp_id = mapa_comportamientos.get(item.comportamiento) if item.comportamiento else None
            convocado = models.ConvocadoAmistoso(
                convocatoria_id = nueva_convocatoria.id,
                jugador_id=item.id_jugador,
                rol=models.RolConvocadoEnum(item.rol.strip().lower()),
                comportamiento_id=comp_id,
            )
            db.add(convocado)

        db.commit()
        db.refresh(nueva_solicitud)

        notificacion = {
            "tipo": "NUEVA_SOLICITUD_AMISTOSO",
            "id_solicitud": nueva_solicitud.id,
            "id_club_retador": club_retador.id,
            "expira_en_segundos": 300,
            "mensaje": f"El club {club_retador.id} te ha enviado un desafío amistoso.",
        }

        # Asumiendo que `club_rival` tiene un atributo `owner_id` para identificar al usuario rival
        await manager.send_personal_message(notificacion, user_id=club_rival.owner_id)

        return schemas.SolicitarAmistosoResponse(
            id_solicitud_amistoso=nueva_solicitud.id,
            mensaje="Notifica al Usuario Retador que la invitación fue enviada exitosamente al rival y confirma el inicio del temporizador de espera",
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