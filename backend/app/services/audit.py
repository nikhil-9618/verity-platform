"""Append-only, hash-chained audit logging."""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.timeutil import iso, utcnow
from app.models.entities import AuditLog

_LOCK = threading.Lock()
GENESIS_HASH = "0" * 64


def _canonical(details: dict[str, Any]) -> str:
    return json.dumps(details, sort_keys=True, separators=(",", ":"), default=str)


def _canonical_timestamp(value: Any) -> str:
    """Normalize timestamps so SQLite (naive UTC) and PostgreSQL (aware) hash identically."""
    if value is None:
        return ""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return value
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _entry_hash(
    prev_hash: str,
    actor_user_id: int | None,
    action: str,
    resource_type: str,
    resource_id: str | None,
    details: dict,
    ip_address: str | None,
    user_agent: str | None,
    created_at: str,
) -> str:
    material = "|".join(
        [
            prev_hash,
            "" if actor_user_id is None else str(actor_user_id),
            action,
            resource_type,
            "" if resource_id is None else str(resource_id),
            _canonical(details),
            ip_address or "",
            user_agent or "",
            created_at,
        ]
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def write_audit(
    db: Session,
    action: str,
    resource_type: str,
    resource_id: str | int | None = None,
    actor_user_id: int | None = None,
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AuditLog:
    """Append one audit record to the hash chain.

    The caller owns the transaction. On PostgreSQL a transaction-scoped advisory
    lock serializes chain appends; an in-process lock covers SQLite and threads.
    """
    details = details or {}
    ip_address = (ip_address or "")[:64] or None
    user_agent = (user_agent or "")[:255] or None
    resource_id_str = None if resource_id is None else str(resource_id)
    with _LOCK:
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": 751933})
        prev = db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(1)).scalar_one_or_none()
        prev_hash = prev.entry_hash if prev else GENESIS_HASH
        created_at = utcnow()
        entry_hash = _entry_hash(
            prev_hash,
            actor_user_id,
            action,
            resource_type,
            resource_id_str,
            details,
            ip_address,
            user_agent,
            _canonical_timestamp(created_at),
        )
        entry = AuditLog(
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id_str,
            details=details,
            ip_address=ip_address,
            user_agent=user_agent,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
            created_at=created_at,
        )
        db.add(entry)
        db.flush()
        return entry


def verify_audit_chain(db: Session) -> dict:
    entries = db.execute(select(AuditLog).order_by(AuditLog.id.asc())).scalars().all()
    prev_hash = GENESIS_HASH
    for entry in entries:
        expected = _entry_hash(
            prev_hash,
            entry.actor_user_id,
            entry.action,
            entry.resource_type,
            entry.resource_id,
            entry.details or {},
            entry.ip_address,
            entry.user_agent,
            _canonical_timestamp(entry.created_at),
        )
        if entry.prev_hash != prev_hash or entry.entry_hash != expected:
            return {"valid": False, "entries": len(entries), "first_invalid_id": entry.id}
        prev_hash = entry.entry_hash
    return {"valid": True, "entries": len(entries), "first_invalid_id": None}


def serialize_audit(entry: AuditLog) -> dict:
    return {
        "id": entry.id,
        "actor_user_id": entry.actor_user_id,
        "action": entry.action,
        "resource_type": entry.resource_type,
        "resource_id": entry.resource_id,
        "details": entry.details or {},
        "ip_address": entry.ip_address,
        "prev_hash": entry.prev_hash,
        "entry_hash": entry.entry_hash,
        "created_at": iso(entry.created_at),
    }
