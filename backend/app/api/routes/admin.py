"""Admin-only user role management and audit chain verification."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DBSession

from app.api.deps import client_meta, require_admin
from app.core.timeutil import iso, utcnow
from app.database.session import get_db
from app.models.entities import AuditLog, RefreshToken, Role, User
from app.schemas.auth import RoleUpdateRequest
from app.services.audit import serialize_audit, verify_audit_chain, write_audit

router = APIRouter(prefix="/admin", tags=["administration"])


def _serialize_admin_user(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role.name if user.role else None,
        "is_active": bool(user.is_active),
        "created_at": iso(user.created_at),
    }


@router.get("/users")
def list_users(admin: User = Depends(require_admin), db: DBSession = Depends(get_db)):
    rows = db.execute(select(User).order_by(User.id.asc())).scalars().all()
    return {"items": [_serialize_admin_user(u) for u in rows], "count": len(rows)}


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
    target.token_version = int(target.token_version) + 1
    db.execute(
        update(RefreshToken).where(RefreshToken.user_id == target.id, RefreshToken.revoked_at.is_(None)).values(revoked_at=utcnow())
    )
    ip, ua = client_meta(request)
    write_audit(db, "admin.role_changed", "user", target.id, admin.id, {"previous_role": previous, "new_role": role_name, "sessions_revoked": True}, ip, ua)
    db.commit()
    db.refresh(target)
    return _serialize_admin_user(target)


@router.get("/audit/verify")
def audit_chain_check(admin: User = Depends(require_admin), db: DBSession = Depends(get_db)):
    return verify_audit_chain(db)


@router.get("/audit")
def recent_audit(limit: int = Query(default=100, ge=1, le=500), admin: User = Depends(require_admin), db: DBSession = Depends(get_db)):
    entries = db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)).scalars().all()
    return {"items": [serialize_audit(e) for e in entries], "count": len(entries)}
