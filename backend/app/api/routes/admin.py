"""Admin-only user management and audit inspection."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session as DBSession

from app.api.deps import client_meta, require_admin
from app.core.config import settings
from app.core.timeutil import iso, utcnow
from app.database.session import get_db
from app.models.entities import AuditLog, RefreshToken, Role, User
from app.schemas.account import AccountActiveRequest
from app.schemas.auth import RoleUpdateRequest
from app.services.audit import serialize_audit, verify_audit_chain, write_audit
from app.services.mailer import provider_status

router = APIRouter(prefix="/admin", tags=["administration"])


def _serialize_admin_user(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role.name if user.role else None,
        "is_active": bool(user.is_active),
        "email_verified": bool(user.email_verified),
        "email_verified_at": iso(user.email_verified_at),
        "created_at": iso(user.created_at),
        "updated_at": iso(user.updated_at),
    }


def _revoke_sessions(db: DBSession, user: User) -> None:
    user.token_version = int(user.token_version) + 1
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


@router.get("/users")
def list_users(
    q: str | None = Query(default=None, max_length=120),
    role: str | None = Query(default=None, max_length=16),
    is_active: bool | None = Query(default=None),
    email_verified: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    admin: User = Depends(require_admin),
    db: DBSession = Depends(get_db),
):
    stmt = select(User)
    if q:
        needle = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(User.email).like(needle), func.lower(User.full_name).like(needle)))
    if role:
        wanted = role.strip().upper()
        if wanted not in ("ADMIN", "ANALYST", "VIEWER"):
            raise HTTPException(status_code=422, detail="role must be ADMIN, ANALYST or VIEWER")
        stmt = stmt.join(Role, Role.id == User.role_id).where(Role.name == wanted)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    if email_verified is not None:
        stmt = stmt.where(User.email_verified.is_(email_verified))

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(User.id.asc()).limit(limit).offset(offset)).scalars().all()
    counts = {
        "total": db.execute(select(func.count(User.id))).scalar_one(),
        "unverified": db.execute(select(func.count(User.id)).where(User.email_verified.is_(False))).scalar_one(),
        "inactive": db.execute(select(func.count(User.id)).where(User.is_active.is_(False))).scalar_one(),
    }
    return {"items": [_serialize_admin_user(u) for u in rows], "count": len(rows), "total": total, "counts": counts}


@router.post("/users/{user_id}/revoke-sessions")
def revoke_user_sessions(user_id: int, request: Request, admin: User = Depends(require_admin), db: DBSession = Depends(get_db)):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    _revoke_sessions(db, target)
    ip, ua = client_meta(request)
    write_audit(
        db,
        "security.session_revoked",
        "user",
        target.id,
        admin.id,
        {"reason": "admin_action", "sessions_revoked": True},
        ip,
        ua,
    )
    db.commit()
    return {"message": "All sessions for this user were revoked.", "user": _serialize_admin_user(target)}


@router.patch("/users/{user_id}/active")
def set_user_active(
    user_id: int,
    payload: AccountActiveRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: DBSession = Depends(get_db),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == admin.id and not payload.is_active:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own account")
    target.is_active = bool(payload.is_active)
    if not target.is_active:
        _revoke_sessions(db, target)
    ip, ua = client_meta(request)
    write_audit(
        db,
        "admin.account_activated" if payload.is_active else "admin.account_deactivated",
        "user",
        target.id,
        admin.id,
        {"is_active": bool(payload.is_active), "sessions_revoked": not payload.is_active},
        ip,
        ua,
    )
    db.commit()
    db.refresh(target)
    return _serialize_admin_user(target)


@router.patch("/users/{user_id}/role")
def update_user_role(user_id: int, payload: RoleUpdateRequest, request: Request, admin: User = Depends(require_admin), db: DBSession = Depends(get_db)):
    role_name = payload.role.strip().upper()
    if role_name not in ("ADMIN", "ANALYST", "VIEWER"):
        raise HTTPException(status_code=422, detail="role must be ADMIN, ANALYST or VIEWER")
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == admin.id and role_name != "ADMIN":
        raise HTTPException(status_code=400, detail="You cannot remove your own admin role")
    role = db.execute(select(Role).where(Role.name == role_name)).scalar_one_or_none()
    if role is None:
        raise HTTPException(status_code=500, detail="Role is not seeded")
    previous = target.role.name if target.role else None
    target.role_id = role.id
    target.role = role
    _revoke_sessions(db, target)
    ip, ua = client_meta(request)
    write_audit(db, "admin.role_changed", "user", target.id, admin.id, {"previous_role": previous, "new_role": role_name, "sessions_revoked": True}, ip, ua)
    db.commit()
    db.refresh(target)
    return _serialize_admin_user(target)


@router.get("/audit/verify")
def audit_chain_check(admin: User = Depends(require_admin), db: DBSession = Depends(get_db)):
    return verify_audit_chain(db)


def _parse_time(value: str | None, label: str) -> datetime | None:
    if not value:
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"{label} must be an ISO-8601 date") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


@router.get("/audit")
def recent_audit(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    actor_user_id: int | None = Query(default=None),
    action: str | None = Query(default=None, max_length=80),
    action_prefix: str | None = Query(default=None, max_length=40),
    resource_type: str | None = Query(default=None, max_length=48),
    since: str | None = Query(default=None, max_length=40),
    until: str | None = Query(default=None, max_length=40),
    admin: User = Depends(require_admin),
    db: DBSession = Depends(get_db),
):
    stmt = select(AuditLog)
    if actor_user_id is not None:
        stmt = stmt.where(AuditLog.actor_user_id == actor_user_id)
    if action:
        stmt = stmt.where(AuditLog.action == action.strip())
    if action_prefix:
        stmt = stmt.where(AuditLog.action.like(f"{action_prefix.strip()}%"))
    if resource_type:
        stmt = stmt.where(AuditLog.resource_type == resource_type.strip())
    start = _parse_time(since, "since")
    end = _parse_time(until, "until")
    if start is not None:
        stmt = stmt.where(AuditLog.created_at >= start)
    if end is not None:
        stmt = stmt.where(AuditLog.created_at <= end)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    entries = db.execute(stmt.order_by(AuditLog.id.desc()).limit(limit).offset(offset)).scalars().all()
    actions = db.execute(select(AuditLog.action).distinct().order_by(AuditLog.action)).scalars().all()
    return {"items": [serialize_audit(e) for e in entries], "count": len(entries), "total": total, "actions": actions}


@router.get("/status")
def admin_status(admin: User = Depends(require_admin), db: DBSession = Depends(get_db)):
    """Safe deployment diagnostics. No secrets, tokens or credentials."""
    dialect = db.bind.dialect.name if db.bind is not None else "unknown"
    return {
        "database": {
            "dialect": dialect,
            "persistent": dialect == "postgresql",
            "url_scheme": settings.DATABASE_URL.split("://", 1)[0],
        },
        "environment": settings.ENVIRONMENT,
        "email": provider_status(),
        "email_verification_required": bool(settings.REQUIRE_EMAIL_VERIFICATION),
        "bootstrap_admin_configured": bool(settings.BOOTSTRAP_ADMIN_EMAIL),
        "frontend_base_url": settings.frontend_base_url,
    }
