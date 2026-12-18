"""Timezone helpers used across database models and API serializers."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def in_seconds(seconds: int) -> datetime:
    return utcnow() + timedelta(seconds=seconds)


def in_days(days: int) -> datetime:
    return utcnow() + timedelta(days=days)
