from app import models, schemas
from app.database import get_db
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session
from app.api.deps import get_user_jwt
from app.auth.jwt import crear_token_cambios_perfil, decodificar_token_cambios_perfil
from app.media import url_imagen_publica
from app.email.cambio import enviar_correo_cambios
from app.email.config import FRONTEND_URL
from pwdlib import PasswordHash
from pwdlib.hashers.bcrypt import BcryptHasher

router = APIRouter(
    prefix="/api/users",
    tags=["Perfil"],
)

pwd_context = PasswordHash((BcryptHasher(),))

def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def _obtener_foto_club(db: Session, user_id: int) -> str | None:
    club = db.query(models.Club).filter(models.Club.owner_id == user_id).first()
    return url_imagen_publica(club.photo) if club else None


@router.get("/confirmar-cambios")
def confirmar_cambios(token: str = Query(""), db: Session = Depends(get_db)):
    estado, user_id, cambios = decodificar_token_cambios_perfil(token)

    if estado == "ok":
        usuario = db.query(models.User).filter(models.User.id == user_id).first()
        if usuario and cambios:
            for campo, valor in cambios.items():
                setattr(usuario, campo, valor)
            db.commit()
        else:
            estado = "invalido"

    return RedirectResponse(f"{FRONTEND_URL}/perfil?actualizacion={estado}")


@router.get(
    "/{id}",
    response_model=schemas.UserPrivateResponse,
    status_code=status.HTTP_200_OK,
)
def obtener_perfil_privado(
    id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt)
):
    if current_user.id != id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para consultar la información privada de este usuario."
        )

    return schemas.UserPrivateResponse(
        id=current_user.id,
        username=current_user.username,
        email=current_user.email,
        club_photo=_obtener_foto_club(db, current_user.id),
    )

@router.patch(
    "/{id}",
    response_model=schemas.UserPrivateResponse,
    status_code=status.HTTP_200_OK,
)
async def actualizar_perfil(
    id: int,
    user_update: schemas.UserUpdateRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_user_jwt)
):
    if current_user.id != id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para modificar el perfil de otro usuario."
        )

    cambios = {}
    email_destino = current_user.email

    if user_update.username is not None and user_update.username != current_user.username:
        if db.query(models.User).filter(models.User.username == user_update.username).first():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El nombre de usuario ya está registrado.")
        cambios["username"] = user_update.username

    if user_update.email is not None and user_update.email != current_user.email:
        if db.query(models.User).filter(models.User.email == user_update.email).first():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El correo electrónico ya está registrado.")
        cambios["email"] = user_update.email
        email_destino = user_update.email 

    if user_update.password is not None:
        if len(user_update.password) < 8:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="La contraseña debe tener al menos 8 caracteres.")
        cambios["hashed_password"] = hash_password(user_update.password)

    if not cambios:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No se enviaron datos para actualizar.")

    token = crear_token_cambios_perfil(current_user.id, cambios)
    background_tasks.add_task(enviar_correo_cambios, email_destino, token)

    return schemas.UserPrivateResponse(
        id=current_user.id,
        username=current_user.username,
        email=current_user.email,
        club_photo=_obtener_foto_club(db, current_user.id),
    )