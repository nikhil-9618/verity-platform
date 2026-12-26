"""Admin-only user management and audit inspection."""
from __future__ import annotations

import logging
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session as DBSession

from app.api.deps import client_meta, require_admin
from app.core.config import settings
from app.core.timeutil import iso, utcnow
from app.database.session import get_db
from app.models.entities import (
    AnalysisJob,
    AuditLog,
    EmailDelivery,
    MediaFile,
    OneTimeToken,
    RefreshToken,
    Report,
    Role,
    TrustedIdentity,
    User,
    VerificationSession,
)
from app.schemas.account import AccountActiveRequest
from app.schemas.auth import RoleUpdateRequest
from app.services.audit import serialize_audit, verify_audit_chain, write_audit
from app.services.mailer import provider_status
from app.services.storage import DatabaseMirror, S3Mirror, get_storage

router = APIRouter(prefix="/admin", tags=["administration"])
logger = logging.getLogger(__name__)


def _serialize_admin_user(user: User) -> dict:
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
    stmt = select(User).where(User.deleted_at.is_(None))
    if q:
        needle = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(User.email).like(needle),
                func.lower(User.full_name).like(needle),
                func.lower(User.login_code).like(needle),
            )
        )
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
    active_rows = User.deleted_at.is_(None)
    counts = {
        "total": db.execute(select(func.count(User.id)).where(active_rows)).scalar_one(),
        "unverified": db.execute(select(func.count(User.id)).where(active_rows, User.email_verified.is_(False))).scalar_one(),
        "inactive": db.execute(select(func.count(User.id)).where(active_rows, User.is_active.is_(False))).scalar_one(),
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


@router.delete("/users/{user_id}")
def delete_user(user_id: int, request: Request, admin: User = Depends(require_admin), db: DBSession = Depends(get_db)):
    """Erase a user's data and hide the account.

    The audit chain stores actor user IDs in its hashes, so the user row is kept
    as an anonymized tombstone: no email, no password, no sessions, no media.
    """
    target = db.get(User, user_id)
    if target is None or target.deleted_at is not None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == admin.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
    if target.role is not None and target.role.name == "ADMIN":
        raise HTTPException(status_code=400, detail="Change the role before deleting an admin account")

    media_rows = db.execute(select(MediaFile).where(MediaFile.owner_id == target.id)).scalars().all()
    job_rows = db.execute(select(AnalysisJob).where(AnalysisJob.owner_id == target.id)).scalars().all()
    report_rows = db.execute(select(Report).where(Report.owner_id == target.id)).scalars().all()
    session_rows = db.execute(select(VerificationSession).where(VerificationSession.owner_id == target.id)).scalars().all()
    identity_rows = db.execute(select(TrustedIdentity).where(TrustedIdentity.owner_id == target.id)).scalars().all()
    refresh_rows = db.execute(select(RefreshToken).where(RefreshToken.user_id == target.id)).scalars().all()
    token_rows = db.execute(select(OneTimeToken).where(OneTimeToken.user_id == target.id)).scalars().all()
    delivery_rows = db.execute(select(EmailDelivery).where(EmailDelivery.user_id == target.id)).scalars().all()

    storage = get_storage()
    for job in job_rows:
        try:
            storage.delete_evidence_dir(job.job_id, db)
        except Exception:  # noqa: BLE001 - cleanup must not block deletion
            logger.warning("Evidence cleanup failed for job %s", job.job_id)
    for media in media_rows:
        try:
            storage.delete_file(media.storage_path, db)
        except Exception:  # noqa: BLE001
            logger.warning("Media cleanup failed for media %s", media.id)

    counts = {
        "media": len(media_rows),
        "jobs": len(job_rows),
        "reports": len(report_rows),
        "verification_sessions": len(session_rows),
        "trusted_identities": len(identity_rows),
    }
    for row in report_rows:
        db.delete(row)
    for row in job_rows:
        db.delete(row)
    for row in media_rows:
        db.delete(row)
    for row in session_rows:
        db.delete(row)
    for row in identity_rows:
        db.delete(row)
    for row in refresh_rows:
        db.delete(row)
    for row in token_rows:
        db.delete(row)
    for row in delivery_rows:
        db.delete(row)
    db.flush()

    ip, ua = client_meta(request)
    old_email_masked = target.email[:2] + "***" + target.email[target.email.find("@"):] if "@" in target.email else "***"
    target.deleted_at = utcnow()
    target.email = f"deleted-user-{target.id}@deleted.invalid"
    target.login_code = None
    target.full_name = "Deleted user"
    target.password_hash = "deleted:" + secrets.token_hex(32)
    target.is_active = False
    target.email_verified = False
    target.email_verified_at = None
    target.token_version = int(target.token_version) + 1
    write_audit(
        db,
        "admin.account_deleted",
        "user",
        target.id,
        admin.id,
        {"deleted_counts": counts, "old_email": old_email_masked, "anonymized": True},
        ip,
        ua,
    )
    db.commit()
    return {"message": "Account data deleted and the account removed from the user list.", "user_id": user_id, "deleted": counts}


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


def _storage_status() -> dict:
    """Report durable-storage usage so an admin can see when to delete media."""
    limit = int(settings.STORAGE_MAX_BYTES)
    backend = settings.STORAGE_BACKEND.strip().lower()
    used: int | None = None
    objects: int | None = None
    mirror = get_storage().mirror
    try:
        if isinstance(mirror, DatabaseMirror):
            backend = "database"
            used = mirror.usage_bytes()
            objects = mirror.object_count()
        elif isinstance(mirror, S3Mirror):
            backend = "s3"
    except Exception:  # noqa: BLE001 - usage must never break the status page
        logger.warning("Storage usage could not be read", exc_info=True)
        used = None
        objects = None
    percent = None
    if used is not None and limit > 0:
        percent = round(min(used / limit, 1.0) * 100, 1)
    return {
        "backend": backend,
        "durable": used is not None,
        "used_bytes": used,
        "limit_bytes": limit,
        "used_percent": percent,
        "objects": objects,
    }


@router.get("/status")
def admin_status(admin: User = Depends(require_admin), db: DBSession = Depends(get_db)):
    """Safe deployment diagnostics. No secrets, tokens or credentials."""
    dialect = db.bind.dialect.name if db.bind is not None else "unknown"
    return {
        "storage": _storage_status(),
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
