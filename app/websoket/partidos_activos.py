from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app import models
from app.database import SessionLocal
from app.websoket.ws_manager import manager


def listar_partidos_activos(db: Session, id_club: int) -> list[dict]:
    partidos = (
        db.query(models.Partido)
        .options(
            joinedload(models.Partido.club1),
            joinedload(models.Partido.club2),
        )
        .filter(
            models.Partido.tipo.in_([models.TipoPartidoEnum.AMISTOSO, models.TipoPartidoEnum.LIGA]),

            models.Partido.estado == models.EstadoPartidoEnum.INICIADO,
            or_(
                models.Partido.id_club1 == id_club,
                models.Partido.id_club2 == id_club,
            ),
        )
        .all()
    )
    return [
        {
            "id_partido": partido.id,
            "id_liga": partido.id_liga,
            "tipo": partido.tipo.value,
            "id_club_local": partido.id_club1,
            "nombre_local": partido.club1.name,
            "id_club_visitante": partido.id_club2,
            "nombre_visitante": partido.club2.name,
            "goles_local": partido.goles_club1,
            "goles_visitante": partido.goles_club2,
            "estado": partido.estado.value,
        }
        for partido in partidos
    ]


def listar_partidos_activos_usuario(db: Session, user_id: int) -> list[dict]:
    club = db.query(models.Club).filter(models.Club.owner_id == user_id).first()
    if club is None:
        return []
    return listar_partidos_activos(db, club.id)


async def emitir_listas_partidos_activos(user_ids: tuple[int, ...]) -> None:
    db = SessionLocal()
    try:
        for user_id in set(user_ids):
            partidos = listar_partidos_activos_usuario(db, user_id)
            await manager.send_active_matches(user_id, partidos)
    finally:
        db.close()