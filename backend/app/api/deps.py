"""Authentication and authorization dependencies."""
from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session as DBSession

from app.core.config import settings
from app.core.net import client_ip
from app.core.security import TokenError, decode_token
from app.database.session import get_db
from app.models.entities import User

bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized(message: str = "Authentication required") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=message,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: DBSession = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized()
    try:
        payload = decode_token(credentials.credentials, expected_type="access")
    except TokenError as exc:
        raise _unauthorized(str(exc)) from exc
    try:
        user_id = int(payload.get("sub", "0"))
    except (TypeError, ValueError) as exc:
        raise _unauthorized("Invalid token subject") from exc
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise _unauthorized("Account is unavailable")
    if int(payload.get("tv", -1)) != int(user.token_version):
        raise _unauthorized("Session has been revoked")
    # Verification is re-checked in the database on every request. The token and
    # the frontend are never trusted for this.
    if settings.REQUIRE_EMAIL_VERIFICATION and not user.email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email verification is required before this account can use protected features.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    current_role = user.role.name if user.role else ""
    if payload.get("role") != current_role:
        raise _unauthorized("Token role is no longer valid")
    return user


def require_roles(*allowed: str) -> Callable:
    def dependency(user: User = Depends(get_current_user)) -> User:
        role = user.role.name if user.role else ""
        if role not in allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role for this action")
        return user

    return dependency


require_analyst = require_roles("ADMIN", "ANALYST")
require_admin = require_roles("ADMIN")


def client_meta(request: Request) -> tuple[str, str | None]:
    return client_ip(request), request.headers.get("user-agent")
