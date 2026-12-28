"""Creates and checks the signed tokens (JWT) that a browser sends with every request.

A token only says who the user is. Role and tenant are read from the database each time, so a
change applies immediately and not only after the token has expired.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt

from app.config.auth import AuthSettings
from app.core.exceptions import AppError

_ALGORITHM = "HS256"


@dataclass(frozen=True)
class TokenContent:
    user_id: UUID
    # Must equal the number stored for the user. A new password raises that number.
    version: int


class NotSignedInError(AppError):
    def __init__(self) -> None:
        super().__init__("Please sign in.", code="not_signed_in", status_code=401)


def create_token(content: TokenContent, settings: AuthSettings) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": str(content.user_id),
        "ver": content.version,
        "iat": now,
        "exp": now + timedelta(minutes=settings.token_minutes),
    }
    return jwt.encode(claims, _secret(settings), algorithm=_ALGORITHM)


def read_token(token: str, settings: AuthSettings) -> TokenContent:
    try:
        claims = jwt.decode(
            token,
            _secret(settings),
            # Never trust the algorithm named in the token: an attacker could choose "none".
            algorithms=[_ALGORITHM],
            options={"require": ["sub", "ver", "iat", "exp"]},
        )
        return TokenContent(user_id=UUID(claims["sub"]), version=int(claims["ver"]))
    except (jwt.InvalidTokenError, ValueError, TypeError) as error:
        raise NotSignedInError from error


def _secret(settings: AuthSettings) -> str:
    if settings.jwt_secret is None:
        raise AppError(
            "Sign-in is not configured. Set PLANTOPS_AUTH__JWT_SECRET.",
            code="auth_not_configured",
            status_code=503,
        )
    return settings.jwt_secret.get_secret_value()
