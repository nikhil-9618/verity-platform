"""Single-use account tokens: issue, consume and invalidate.

Only the keyed SHA-256 hash of a token is stored. A token is valid when the
row exists, it is not used, and it has not expired.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session as DBSession

from app.core.config import settings
from app.core.security import hash_url_token, new_url_token
from app.core.timeutil import iso, utcnow
from app.models.entities import OneTimeToken, User

PURPOSE_VERIFICATION = "EMAIL_VERIFICATION"
PURPOSE_RESET = "PASSWORD_RESET"

MIN_TOKEN_LENGTH = 20


class TokenProblem(Exception):
    """A token is unknown, expired or already used. The reason is safe to log."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)

    @property
    def message(self) -> str:
        if self.reason == "expired":
            return "This link has expired. Request a new one."
        if self.reason == "used":
            return "This link was already used. Request a new one."
        return "This link is invalid. Request a new one."


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def invalidate_unused(db: DBSession, user_id: int, purpose: str) -> int:
    result = db.execute(
        update(OneTimeToken)
        .where(
            OneTimeToken.user_id == user_id,
            OneTimeToken.purpose == purpose,
            OneTimeToken.used_at.is_(None),
        )
        .values(used_at=utcnow())
    )
    return int(result.rowcount or 0)


def issue_token(
    db: DBSession,
    user: User,
    purpose: str,
    *,
    ttl_minutes: int | None = None,
    request_ip: str | None = None,
) -> str:
    """Create a new token for the user and return the raw value exactly once."""
    if ttl_minutes is None:
        ttl_minutes = (
            settings.EMAIL_VERIFICATION_TTL_MINUTES
            if purpose == PURPOSE_VERIFICATION
            else settings.PASSWORD_RESET_TTL_MINUTES
        )
    invalidate_unused(db, user.id, purpose)
    raw = new_url_token(32)
    row = OneTimeToken(
        user_id=user.id,
        purpose=purpose,
        token_hash=hash_url_token(raw),
        expires_at=utcnow() + _minutes(ttl_minutes),
        request_ip=(request_ip or "")[:64] or None,
    )
    db.add(row)
    db.flush()
    return raw


def _minutes(minutes: int):
    from datetime import timedelta

    return timedelta(minutes=max(1, int(minutes)))


def consume_token(db: DBSession, raw_token: str, purpose: str) -> OneTimeToken:
    """Return the matching unused, unexpired token row, or raise TokenProblem."""
    token = (raw_token or "").strip()
    if len(token) < MIN_TOKEN_LENGTH:
        raise TokenProblem("invalid")
    row = db.execute(
        select(OneTimeToken).where(
            OneTimeToken.token_hash == hash_url_token(token),
            OneTimeToken.purpose == purpose,
        )
    ).scalar_one_or_none()
    if row is None:
        raise TokenProblem("invalid")
    if row.used_at is not None:
        raise TokenProblem("used")
    expires = _as_utc(row.expires_at)
    if expires is None or expires <= utcnow():
        raise TokenProblem("expired")
    return row


def mark_used(db: DBSession, token: OneTimeToken) -> None:
    token.used_at = utcnow()


def token_summary(token: OneTimeToken) -> dict:
    return {
        "purpose": token.purpose,
        "expires_at": iso(token.expires_at),
        "used": token.used_at is not None,
    }
