from app import models, schemas
from app.database import get_db
from fastapi import APIRouter, Depends, HTTPException, status, File, Form, UploadFile, Query
from sqlalchemy.orm import Session
from app.auth.jwt import get_user_jwt
from app.crud.comportamientos import crear_comportamientos_default
from app.crud.club import get_club_by_id
from typing import Optional
import os
import shutil
import uuid
from pathlib import Path

router = APIRouter(
    prefix="/api/clubes",
    tags=["Clubes"],
)

MAX_FILE_SIZE = 1024 * 1024  # 1 MB
UPLOAD_DIR = str(Path(__file__).resolve().parents[2] / "static" / "uploads")

# Crear Club
@router.post(
    "/",
    response_model=schemas.ClubResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": schemas.ErrorResponse, "description": "Error de validación en formato"},
        401: {"model": schemas.ErrorResponse, "description": "No autorizado (JWT inválido)"},
        403: {"model": schemas.ErrorResponse, "description": "Usuario con con club existente"},
        409: {"model": schemas.ErrorResponse, "description": "Nombre ya creado"}
    }
)
async def crear_club(
    name: str = Form(..., min_length=3, max_length=100, description="Nombre del club"),
    photo: UploadFile = File(..., description="Foto del club (Requerida)"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt)
):

    # 1. Validación BD: El usuario solo puede poseer un club
    existing_user_club = db.query(models.Club).filter(models.Club.owner_id == current_user.id).first()
    if existing_user_club:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El usuario ya posee un club registrado. Solo se permite un club por usuario."
        )

    # 2. Validación BD: El nombre del club debe ser único
    existing_name = db.query(models.Club).filter(models.Club.name == name).first()
    if existing_name:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"El nombre de club '{name}' ya está en uso."
        )

    # 3. Validación de Archivo: Formato permitido
    if photo.content_type not in ["image/jpeg"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La foto debe ser un archivo de imagen válido (JPG/JPEG)."
        )

    # 4. Validación de Archivo: Tamaño máximo (< 1 MB)
    photo.file.seek(0, 2)
    file_size = photo.file.tell()
    photo.file.seek(0)

    if file_size > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El archivo de la imagen supera el límite permitido de 1 MB."
        )

    # 5. Asegurar que la carpeta de destino exista en el servidor
    os.makedirs(UPLOAD_DIR, exist_ok=True)

    # 6. Guardar archivo en el disco
    file_extension = photo.filename.split(".")[-1] if "." in photo.filename else "jpg"
    filename = f"{uuid.uuid4()}.{file_extension}"
    unique_filename = os.path.join(UPLOAD_DIR, filename)

    with open(unique_filename, "wb") as buffer:
        shutil.copyfileobj(photo.file, buffer)

    # 7. Crear el registro en la base de datos
    new_club = models.Club(
        name=name,
        photo=f"/static/uploads/{filename}",
        owner_id=current_user.id
    )

    db.add(new_club)
    db.flush()
    crear_comportamientos_default(db, new_club.id)
    db.commit()
    db.refresh(new_club)

    return schemas.ClubResponse.model_validate(new_club)

@router.get(
    "",
    response_model=list[schemas.ClubResponse],
    status_code=status.HTTP_200_OK,
)
def listar_clubes(
    nombre: Optional[str] = Query(None, description="Filtra clubes por nombre"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt),
):
    query = db.query(models.Club).filter(models.Club.owner_id != current_user.id)
    
    if nombre and nombre.strip():
        query = query.filter(models.Club.nombre.ilike(f"%{nombre.strip()}%"))

    return query.all()

@router.get(
    "/{id_club}",
    response_model=schemas.ClubSolicitudBase,
    status_code=status.HTTP_200_OK,
)
def obtener_perfil_club(
    id_club : int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt),
):
    existing_user_club = db.query(models.Club).filter(models.Club.owner_id == current_user.id).first()
    if not existing_user_club:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Se permite esta funcion si usted posee un club"
        )

    club_finded = get_club_by_id(db,id_club)
    if not club_finded:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Club no encontrado"
        )

    return schemas.ClubSolicitudBase(
            nombre_club = club_finded.name,
            avatar_url =  club_finded.photo,
            id =  club_finded.id,
        )