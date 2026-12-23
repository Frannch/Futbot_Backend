import logging
from fastapi_mail import FastMail, MessageSchema, MessageType
from app.email.config import BACKEND_URL, conf

logger = logging.getLogger(__name__)

async def enviar_correo_cambios(email_destino: str, token: str) -> None:
    enlace = f"{BACKEND_URL}/api/users/confirmar-cambios?token={token}"
    mensaje = MessageSchema(
        subject="Confirma los cambios en tu cuenta",
        recipients=[email_destino],
        body=f'<p>Para aplicar los cambios en tu cuenta, hacé clic en el siguiente enlace: <a href="{enlace}">Confirmar cambios</a></p>',
        subtype=MessageType.html,
    )
    try:
        await FastMail(conf).send_message(mensaje)
    except Exception:
        logger.exception("No se pudo enviar el correo de confirmación a: %s", email_destino)