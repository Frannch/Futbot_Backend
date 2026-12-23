import os 

from dotenv import load_dotenv
from fastapi_mail import ConnectionConfig

load_dotenv()

BACKEND_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000")
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")
# en 0 los usuarios quedan verificados al registrarse y no se manda mail
VERIFICACION_EMAIL_ACTIVA = os.getenv("VERIFICACION_EMAIL_ACTIVA", "1") == "1"

# los defaults para que levante cuando falte el .env
conf = ConnectionConfig(
    MAIL_USERNAME=os.getenv("MAIL_USERNAME", ""),
    MAIL_PASSWORD=os.getenv("MAIL_PASSWORD", ""),
    MAIL_FROM=os.getenv("MAIL_FROM", "noreply@futbot.com"),
    MAIL_FROM_NAME="FútBot",
    MAIL_SERVER=os.getenv("MAIL_SERVER", "smtp.gmail.com"),
    MAIL_PORT=int(os.getenv("MAIL_PORT", "587")),
    MAIL_STARTTLS=True,
    MAIL_SSL_TLS=False,
    USE_CREDENTIALS=True,
    VALIDATE_CERTS=True,
    SUPPRESS_SEND=int(os.getenv("MAIL_SUPPRESS_SEND", "0")),
)