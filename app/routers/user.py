from app import models, schemas
from app.database import get_db
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pwdlib import PasswordHash
from pwdlib.hashers.bcrypt import BcryptHasher
from sqlalchemy.orm import Session
from app.auth.jwt import verificar_password, crear_token_jwt, decodificar_token_verificacion
from app.email.config import FRONTEND_URL, VERIFICACION_EMAIL_ACTIVA
from app.email.verification import programar_verificacion, puede_reenviar
from fastapi.responses import JSONResponse, RedirectResponse
from app.email.recuperacion import puede_reenviar_recuperacion,programar_recuperacion
from app.auth.jwt import decodificar_token_recuperacion


pwd_context = PasswordHash((BcryptHasher(),))

MENSAJE_REENVIO = "Si el email esta registrado y sin verificar, te enviamos un nuevo enlace"

def hash_password(password: str) -> str:
    return pwd_context.hash(password)


router = APIRouter(
    prefix="/api/auth",
    tags=["Autenticación y Usuarios"],
)

#REGISTRARSE
@router.post(
    "/registro",
    response_model=schemas.UserRegisterResponse,
    status_code=status.HTTP_201_CREATED,
)
def registrar_usuario(
    user_data: schemas.UserRegisterRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
    
):
    user_existente = (
        db.query(models.User)
        .filter(models.User.username == user_data.username)
        .first()
    )
    if user_existente:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El nombre de usuario ya está registrado.",
        )

    email_existente = (
        db.query(models.User).filter(models.User.email == user_data.email).first()
    )
    if email_existente:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El correo electrónico ya está registrado.",
        )

    nuevo_usuario = models.User(
        username=user_data.username,
        email=user_data.email,
        hashed_password=hash_password(user_data.password),
        is_verified=not VERIFICACION_EMAIL_ACTIVA,
    )
    db.add(nuevo_usuario)
    db.commit()
    db.refresh(nuevo_usuario)

    # el mail sale despues de responder por lo que no frena el registro
    if VERIFICACION_EMAIL_ACTIVA:
        programar_verificacion(background_tasks, db, nuevo_usuario)

    return schemas.UserRegisterResponse(
        id=nuevo_usuario.id,
        username=nuevo_usuario.username,
        email=nuevo_usuario.email,
        mensaje="Usuario registrado exitosamente. Revisa tu correo para verificar la cuenta",
    )

#INICIO DE SESIÓN
@router.post(
    "/login",
    response_model=schemas.LoginResponse,
    status_code=status.HTTP_200_OK,
    responses={
        400: {"model": schemas.ErrorResponse, "description": "Casillas vacías"},
        401: {"model": schemas.ErrorResponse, "description": "Credenciales inválidas"},
        403: {"model": schemas.ErrorResponse, "description": "Cuenta sin verificar"}
    },
)
def login(user_data: schemas.UserLoginRequest, db: Session = Depends(get_db)):
    if not user_data.username.strip() or not user_data.password.strip():
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error": "Hay campos vacios"}
        )

    usuario = (
        db.query(models.User)
        .filter(models.User.username == user_data.username)
        .first()
    )

    if not usuario or not verificar_password(user_data.password, usuario.hashed_password):
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"error": "Nombre de usuario o contraseña incorrectos"}
        )

    if not usuario.is_verified:
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={"error": "Tenés que verificar tu email antes de iniciar sesión."}
        )

    club_usuario = (
        db.query(models.Club)
        .filter(usuario.id == models.Club.owner_id)
        .first()
    )

    token_jwt = crear_token_jwt(data={"sub": usuario.username, "user_id": usuario.id})

    return schemas.LoginResponse(
        token=token_jwt,
        user_id=usuario.id,
        mensaje="autenticación exitosa",
        tiene_club= club_usuario.id if club_usuario else None
    )

# VERIFICAR EMAIL

@router.get("/verificar-email")
def verificar_email(token: str = Query(""), db: Session = Depends(get_db)):
    estado, user_id = decodificar_token_verificacion(token)

    if estado == "ok":
        usuario = db.query(models.User).filter(models.User.id == user_id).first()
        if usuario is None:
            estado = "invalido"
        elif not usuario.is_verified:
            usuario.is_verified = True
            db.commit()

    return RedirectResponse(f"{FRONTEND_URL}/verificacion?estado={estado}")


# REENVIAR VERIFCACION

@router.post(
    "/reenviar-verificacion",
    response_model=schemas.MensajeResponse,
    status_code=status.HTTP_200_OK,
)
def reenviar_verificacion(
    datos: schemas.ReenviarVerificacionRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    usuario = db.query(models.User).filter(models.User.email == datos.email).first()

    if usuario and not usuario.is_verified and puede_reenviar(usuario):
        programar_verificacion(background_tasks, db, usuario)

    return schemas.MensajeResponse(mensaje=MENSAJE_REENVIO)

@router.post(
    "/forgot-password",
    response_model=schemas.MensajeResponse,
    status_code=status.HTTP_200_OK,
)
async def forgot_password(
    data: schemas.ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    MENSAJE_NEUTRO = "Si el correo está registrado, recibirás un enlace para restablecer tu contraseña"
    
    usuario = db.query(models.User).filter(models.User.email == data.email).first()

    if usuario and puede_reenviar_recuperacion(usuario):
        programar_recuperacion(background_tasks, db, usuario)
        
    return schemas.MensajeResponse(mensaje=MENSAJE_NEUTRO)

@router.post(
    "/reset-password",
    response_model=schemas.MensajeResponse,
    status_code=status.HTTP_200_OK,
)
def reset_password(
    data: schemas.ResetPasswordRequest,
    db: Session = Depends(get_db)
):
    estado, user_id = decodificar_token_recuperacion(data.token)
    
    if estado != "ok":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"El token de recuperación es {estado} o inválido."
        )
        
    usuario = db.query(models.User).filter(models.User.id == user_id).first()
    if not usuario:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Usuario no encontrado."
        )
        
    usuario.hashed_password = hash_password(data.new_password)
    db.commit()
    
    return schemas.MensajeResponse(mensaje="Contraseña actualizada exitosamente.")