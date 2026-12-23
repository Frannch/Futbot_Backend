from sqlalchemy.orm import Session
from datetime import datetime, timezone
from app import models, schemas



def comprobar_rival(db : Session,id : int,id_peticion : int):
    return (
        db.query(models.SolicitudAmistoso)
        .filter(
            models.SolicitudAmistoso.id == id_peticion,
            models.SolicitudAmistoso.id_club_rival == id,
            models.SolicitudAmistoso.estado == models.EstadoSolicitudEnum.PENDIENTE
        )
        .first()
    )

def esta_expirada(peticion:models.SolicitudAmistoso):
    ahora = datetime.now(timezone.utc).replace(tzinfo=None)
    return ahora >= peticion.fecha_expiracion

def obtener_jugadores(db : Session,club : models.Club,jugadores: list[int]): 
    return(
         db.query(models.Jugador)
        .filter(
            models.Jugador.id.in_(jugadores),
            models.Jugador.club_id == club.id,
        )
        .all()
    )

def obtener_comportamiento(db: Session,club : models.Club, comportamiento : list[str]):
    return(
        db.query(models.Comportamiento)
        .filter(
            models.Comportamiento.nombre.in_(comportamiento),
            models.Comportamiento.club_id == club.id,
        )
        .all()
    )

