"""Secret-code registration, login and session routes.

Email login, email registration, email verification and email password reset
were removed. An account is a 4-character secret code plus a password.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DBSession

from app.api.deps import client_meta, get_current_user
from app.core.config import settings
from app.core.security import (
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    password_needs_rehash,
    validate_password_strength,
    verify_password,
)
from app.core.timeutil import iso, utcnow
from app.database.session import get_db
from app.models.entities import AuditLog, RefreshToken, Role, User
from app.schemas.auth import (
    CodeCheckRequest,
    CodeLoginRequest,
    CodeRegisterRequest,
    PasswordChangeRequest,
    RefreshRequest,
)
from app.security.rate_limit import enforce_rate_limit
from app.services.audit import serialize_audit, write_audit

router = APIRouter(prefix="/auth", tags=["authentication"])
REFRESH_COOKIE = "refresh_token"
COOKIE_PATH = f"{settings.API_V1_PREFIX}/auth"


def serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "login_code": user.login_code,
        "full_name": user.full_name,
        "role": user.role.name if user.role else None,
        "is_active": bool(user.is_active),
        "email_verified": bool(user.email_verified),
        "email_verified_at": iso(user.email_verified_at),
        "created_at": iso(user.created_at),
    }


def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE,
        value=token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path=COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(key=REFRESH_COOKIE, path=COOKIE_PATH)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _issue_tokens(db: DBSession, user: User, response: Response) -> tuple[str, int]:
    role_name = user.role.name if user.role else "ANALYST"
    access, expires_in = create_access_token(user.id, role_name, int(user.token_version))
    refresh, jti, expires_at = create_refresh_token(user.id, int(user.token_version))
    db.add(RefreshToken(user_id=user.id, jti=jti, expires_at=expires_at))
    _set_refresh_cookie(response, refresh)
    return access, expires_in


def _normalize_code(value: str) -> str:
    return value.strip().upper()


@router.post("/code-check")
def code_check(payload: CodeCheckRequest, request: Request, db: DBSession = Depends(get_db)):
    """Resolve a secret code before the password step. Never reveals the password."""
    enforce_rate_limit(request, "auth", settings.AUTH_RATE_LIMIT_PER_MINUTE)
    code = _normalize_code(payload.code)
    user = db.execute(select(User).where(User.login_code == code)).scalar_one_or_none()
    if user is None or user.deleted_at is not None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No account uses this secret code")
    return {"code": code, "full_name": user.full_name, "role": user.role.name if user.role else "ANALYST"}


@router.post("/code-register", status_code=status.HTTP_201_CREATED)
def code_register(payload: CodeRegisterRequest, request: Request, response: Response, db: DBSession = Depends(get_db)):
    """Create an account with a 4-character secret code and a password. No email is used."""
    enforce_rate_limit(request, "auth", settings.AUTH_RATE_LIMIT_PER_MINUTE)
    problems = validate_password_strength(payload.password)
    if problems:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=" ".join(problems))
    code = _normalize_code(payload.code)
    existing = db.execute(select(User).where(User.login_code == code)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This secret code is already in use")
    role = db.execute(select(Role).where(Role.name == "ANALYST")).scalar_one_or_none()
    if role is None:
        role = Role(name="ANALYST", description="Can upload, analyze and run verification workflows")
        db.add(role)
        db.flush()
    user = User(
        email=f"{code.lower()}@code.local",
        login_code=code,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role_id=role.id,
        role=role,
        is_active=True,
        token_version=1,
        email_verified=True,
        email_verified_at=utcnow(),
    )
    db.add(user)
    db.flush()
    ip, ua = client_meta(request)
    write_audit(db, "auth.registered", "user", user.id, user.id, {"role": role.name, "method": "secret_code"}, ip, ua)
    access, expires_in = _issue_tokens(db, user, response)
    db.commit()
    db.refresh(user)
    return {
        "access_token": access,
        "token_type": "bearer",
        "expires_in": expires_in,
        "user": serialize_user(user),
        "verification_required": False,
        "email_verified": True,
    }


@router.post("/code-login")
def code_login(payload: CodeLoginRequest, request: Request, response: Response, db: DBSession = Depends(get_db)):
    """Sign in with a secret code and its password."""
    enforce_rate_limit(request, "auth", settings.AUTH_RATE_LIMIT_PER_MINUTE)
    code = _normalize_code(payload.code)
    ip, ua = client_meta(request)
    user = db.execute(select(User).where(User.login_code == code)).scalar_one_or_none()
    if user is None or user.deleted_at is not None or not verify_password(payload.password, user.password_hash):
        write_audit(
            db,
            "auth.login_failed",
            "user",
            user.id if user else None,
            user.id if user else None,
            {"reason": "invalid_code_or_password", "method": "secret_code"},
            ip,
            ua,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid secret code or password", headers={"WWW-Authenticate": "Bearer"})
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled")
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
    access, expires_in = _issue_tokens(db, user, response)
    write_audit(db, "auth.login", "user", user.id, user.id, {"role": user.role.name if user.role else None, "method": "secret_code"}, ip, ua)
    db.commit()
    return {
        "access_token": access,
        "token_type": "bearer",
        "expires_in": expires_in,
        "user": serialize_user(user),
        "verification_required": False,
        "email_verified": bool(user.email_verified),
    }


@router.post("/refresh")
def refresh(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = Body(default=None),
    db: DBSession = Depends(get_db),
):
    enforce_rate_limit(request, "auth", settings.AUTH_RATE_LIMIT_PER_MINUTE)
    raw = (payload.refresh_token if payload else None) or request.cookies.get(REFRESH_COOKIE)
    if not raw:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token is missing")
    try:
        claims = decode_token(raw, expected_type="refresh")
    except TokenError as exc:
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token is invalid or expired") from exc
    jti = str(claims.get("jti", ""))
    try:
        user_id = int(claims.get("sub", "0"))
    except (TypeError, ValueError) as exc:
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token is invalid or expired") from exc
    row = db.execute(select(RefreshToken).where(RefreshToken.jti == jti).with_for_update()).scalar_one_or_none()
    now = utcnow()
    expires_at = _as_utc(row.expires_at) if row else None
    if row is not None and row.user_id == user_id and row.revoked_at is not None:
        # Reuse of an already rotated or revoked token: revoke all active refresh sessions.
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        ip, ua = client_meta(request)
        write_audit(db, "auth.refresh_reuse_detected", "user", user_id, user_id, {}, ip, ua)
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token has been revoked or expired")
    if row is None or expires_at is None or expires_at <= now or row.user_id != user_id:
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token has been revoked or expired")
    user = db.get(User, user_id)
    if user is None or not user.is_active or int(claims.get("tv", -1)) != int(user.token_version):
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session is no longer valid")
    role_name = user.role.name if user.role else "ANALYST"
    access, expires_in = create_access_token(user.id, role_name, int(user.token_version))
    new_refresh, new_jti, new_expires = create_refresh_token(user.id, int(user.token_version))
    row.revoked_at = now
    row.replaced_by_jti = new_jti
    db.add(RefreshToken(user_id=user.id, jti=new_jti, expires_at=new_expires))
    ip, ua = client_meta(request)
    write_audit(db, "auth.refreshed", "user", user.id, user.id, {}, ip, ua)
    db.commit()
    _set_refresh_cookie(response, new_refresh)
    return {
        "access_token": access,
        "token_type": "bearer",
        "expires_in": expires_in,
        "user": serialize_user(user),
        "verification_required": False,
        "email_verified": bool(user.email_verified),
    }


@router.post("/logout")
def logout(request: Request, response: Response, payload: RefreshRequest | None = Body(default=None), db: DBSession = Depends(get_db)):
    raw = (payload.refresh_token if payload else None) or request.cookies.get(REFRESH_COOKIE)
    if raw:
        try:
            claims = decode_token(raw, expected_type="refresh")
            jti = str(claims.get("jti", ""))
            row = db.execute(select(RefreshToken).where(RefreshToken.jti == jti)).scalar_one_or_none()
            if row is not None and row.revoked_at is None:
                row.revoked_at = utcnow()
                ip, ua = client_meta(request)
                write_audit(db, "auth.logout", "user", row.user_id, row.user_id, {}, ip, ua)
                db.commit()
        except TokenError:
            pass
    _clear_refresh_cookie(response)
    return {"message": "Signed out."}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return serialize_user(user)


@router.post("/password")
def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: DBSession = Depends(get_db),
):
    enforce_rate_limit(request, "password")
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    problems = validate_password_strength(payload.new_password)
    if problems:
        raise HTTPException(status_code=422, detail=" ".join(problems))
    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=422, detail="New password must be different from the current password")
    user.password_hash = hash_password(payload.new_password)
    user.token_version = int(user.token_version) + 1
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    ip, ua = client_meta(request)
    write_audit(db, "auth.password_changed", "user", user.id, user.id, {"sessions_revoked": True}, ip, ua)
    db.commit()
    _clear_refresh_cookie(response)
    return {"message": "Password changed. All sessions were signed out. Sign in again."}


@router.get("/audit")
def my_audit(limit: int = 50, user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    limit = max(1, min(limit, 200))
    entries = db.execute(
        select(AuditLog).where(AuditLog.actor_user_id == user.id).order_by(AuditLog.id.desc()).limit(limit)
    ).scalars().all()
    return {"items": [serialize_audit(e) for e in entries], "count": len(entries)}
