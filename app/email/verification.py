import logging
from datetime import datetime, timedelta, timezone

from fastapi import BackgroundTasks
from fastapi_mail import FastMail, MessageSchema, MessageType
from sqlalchemy.orm import Session

from app import models
from app.auth.jwt import crear_token_verificacion
from app.email.config import BACKEND_URL, conf

logger = logging.getLogger(__name__)

ESPERA_REENVIO_SEGUNDOS = 60


def _ahora() -> datetime:
    # sin zona horaria, igual que lo que devuelve sqlite
    return datetime.now(timezone.utc).replace(tzinfo=None)


# Mejorar el estilo del mail

async def enviar_correo_verificacion(email: str, token: str) -> None:
    enlace = f"{BACKEND_URL}/api/auth/verificar-email?token={token}"
    mensaje = MessageSchema(
        subject="Verifica tu cuenta de FutBot",
        recipients=[email],
        body=(
            "<p>Hola! Para activar tu cuenta hace clic en el enlace:</p>"
            f'<p><a href="{enlace}">Verificar mi cuenta</a></p>'
            "<p>El enlace vence en 15 minutos.</p>"
        ),
        subtype=MessageType.html,
    )
    try:
        await FastMail(conf).send_message(mensaje)
    except Exception:
        # si falla no rompemos el registro, queda en el log
        logger.exception("no se pudo enviar el correo de verificacion al mail: %s", email)


def puede_reenviar(user: models.User) -> bool:
    ultimo = user.verification_email_sent_at
    """ operador or impide que ocurra un error en tiempo de ejecucion
        al intentar hacer una operacion aritmetica con un None (Lazy Evaluation)
    """
    return ultimo is None or _ahora() - ultimo >= timedelta(seconds=ESPERA_REENVIO_SEGUNDOS)


def programar_verificacion(background_tasks: BackgroundTasks, db: Session, user: models.User) -> None:
    token = crear_token_verificacion(user.id)
    user.verification_email_sent_at = _ahora()
    db.commit()
    background_tasks.add_task(enviar_correo_verificacion, user.email, token)