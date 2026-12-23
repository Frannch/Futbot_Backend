import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app import models
from app.auth.jwt import ALGORITHM, SECRET_KEY
from app.database import get_db


bearer_scheme = HTTPBearer(auto_error=False)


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
