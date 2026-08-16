import jwt
from fastapi import Depends, Request

from app.config import Settings, get_settings
from app.errors import UnauthorizedError


class Principal:
    def __init__(self, user_id: str) -> None:
        self.user_id = user_id


def current_principal(request: Request, settings: Settings = Depends(get_settings)) -> Principal:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise UnauthorizedError("Missing bearer token")

    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            audience=settings.jwt_audience,
            options={"verify_aud": settings.jwt_audience is not None},
        )
    except jwt.PyJWTError as exc:
        raise UnauthorizedError(f"Invalid token: {exc}") from exc

    subject = claims.get("sub")
    if not subject:
        raise UnauthorizedError("Token is missing the sub claim")
    return Principal(user_id=str(subject))
