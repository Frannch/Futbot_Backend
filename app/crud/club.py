from sqlalchemy.orm import Session

from app import models


def get_club_by_owner(db: Session, owner_id: int) -> models.Club | None:

    return (
        db.query(models.Club)
        .filter(models.Club.owner_id == owner_id)
        .first()
    )

def get_club_by_id(db:Session,id:int) -> models.Club | None:
    return (
        db.query(models.Club)
        .filter(models.Club.id == id)
        .first()
    )
