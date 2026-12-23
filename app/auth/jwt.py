import jwt
from datetime import datetime, timedelta, timezone
from pwdlib import PasswordHash
from pwdlib.hashers.bcrypt import BcryptHasher
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app import models
from app.database import get_db


SECRET_KEY = "futb0t_es_l0_mej0r"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24
VERIFICATION_TOKEN_EXPIRE_MINUTES = 15
TIPO_VERIFICACION = "verificacion_email"
TIPO_RECUPERACION = "password-reset"

bearer_scheme = HTTPBearer(auto_error=False)

password_hash_context = PasswordHash((BcryptHasher(),))


def verificar_password(plain_password: str, hashed_password: str) -> bool:
    return password_hash_context.verify(plain_password, hashed_password)


def crear_token_jwt(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def get_user_jwt(
	credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
	db: Session = Depends(get_db),
) -> models.User:
	unauthorized = HTTPException(
		status_code=status.HTTP_401_UNAUTHORIZED,
		detail="Token ausente, inválido o vencido.",
		headers={"WWW-Authenticate": "Bearer"},
	)

	if credentials is None:
		raise unauthorized

	try:
		payload = jwt.decode(
			credentials.credentials,
			SECRET_KEY,
			algorithms=[ALGORITHM],
		)
	except jwt.InvalidTokenError as exc:
		raise unauthorized from exc

	user_id = payload.get("user_id")
	if not isinstance(user_id, int):
		raise unauthorized

	user = db.query(models.User).filter(models.User.id == user_id).first()
	if user is None:
		raise unauthorized

	return user

def decodificar_token_ws(token: str) -> dict | None:
    """Decodifica un token JWT y retorna su payload o None si es inválido/vencido."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("user_id")
        if not isinstance(user_id, int):
            return None
        return payload
    except jwt.InvalidTokenError:
        return None
    
def crear_token_verificacion(user_id: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=VERIFICATION_TOKEN_EXPIRE_MINUTES)
    to_encode = {"tipo": TIPO_VERIFICACION, "id_verificar": user_id, "exp" : expire}
    
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt



def decodificar_token_verificacion(token: str) -> tuple[str, int | None]:
    """Decodifica el token JWT de verificacion de email y retorna (estado, user_id | None)
    para diferenciar los tipos de error"""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        return "expirado", None
    except jwt.InvalidTokenError:
        return "invalido", None
    
    user_id = payload.get("id_verificar")
    if payload.get("tipo") != TIPO_VERIFICACION or not isinstance(user_id, int):
        return "invalido", None
    return "ok", user_id


def crear_token_cambios_perfil(user_id: int, cambios: dict) -> str:
    payload = {
        "sub": str(user_id),
        "cambios": cambios,  # Diccionario con los campos a modificar
        "type": "cambios_perfil",
        "exp": datetime.now(timezone.utc) + timedelta(VERIFICATION_TOKEN_EXPIRE_MINUTES)
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

def decodificar_token_cambios_perfil(token: str):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        return "expirado", None, None
    except jwt.InvalidTokenError:
        return "invalido", None, None

    if payload.get("type") != "cambios_perfil":
        return "invalido", None, None

    try:
        user_id = int(payload.get("sub"))
    except (TypeError, ValueError):
        return "invalido", None, None

    return "ok", user_id, payload.get("cambios")


def crear_token_recuperacion(user_id: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=VERIFICATION_TOKEN_EXPIRE_MINUTES)
    to_encode = {"tipo": TIPO_RECUPERACION, "id_verificar": user_id, "exp": expire}
    
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def decodificar_token_recuperacion(token: str) -> tuple[str, int | None]:
    """Decodifica el token JWT de recuperación de contraseña y retorna (estado, user_id | None)"""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        return "expirado", None
    except jwt.InvalidTokenError:
        return "invalido", None
    
    user_id = payload.get("id_verificar")
    if payload.get("tipo") != TIPO_RECUPERACION or not isinstance(user_id, int):
        return "invalido", None
    return "ok", user_id

