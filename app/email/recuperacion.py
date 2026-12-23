import logging
from datetime import datetime, timedelta, timezone

from fastapi import BackgroundTasks
from fastapi_mail import FastMail, MessageSchema, MessageType
from sqlalchemy.orm import Session

from app import models
from app.auth.jwt import crear_token_recuperacion
from app.email.config import FRONTEND_URL, conf

logger = logging.getLogger(__name__)

ESPERA_REENVIO_RECUPERACION_SEGUNDOS = 60


def _ahora() -> datetime:
    # sin zona horaria, igual que lo que devuelve sqlite
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def enviar_correo_recuperacion(email: str, token: str) -> None:
    # El enlace apunta al frontend para que el usuario ingrese su nueva contraseña
    enlace = f"{FRONTEND_URL}/reset-password?token={token}"
    mensaje = MessageSchema(
        subject="Recuperación de contraseña de FútBot",
        recipients=[email],
        body=(
            "<p>Hola! Solicitaste restablecer tu contraseña. Hacé clic en el siguiente enlace:</p>"
            f'<p><a href="{enlace}">Restablecer contraseña</a></p>'
            "<p>El enlace vence en 15 minutos. Si no solicitaste esto, ignorá este mensaje.</p>"
        ),
        subtype=MessageType.html,
    )
    try:
        await FastMail(conf).send_message(mensaje)
    except Exception:
        logger.exception("No se pudo enviar el correo de recuperación al mail: %s", email)


def puede_reenviar_recuperacion(user: models.User) -> bool:
    ultimo = user.password_reset_sent_at
    return ultimo is None or _ahora() - ultimo >= timedelta(seconds=ESPERA_REENVIO_RECUPERACION_SEGUNDOS)


def programar_recuperacion(background_tasks: BackgroundTasks, db: Session, user: models.User) -> None:
    token = crear_token_recuperacion(user.id)
    user.password_reset_sent_at = _ahora()
    db.commit()
    background_tasks.add_task(enviar_correo_recuperacion, user.email, token)