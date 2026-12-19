"""Client address helpers for direct and reverse-proxied requests."""
from __future__ import annotations

from ipaddress import ip_address

from fastapi import Request

from app.core.config import settings


def _parse_ip(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return str(ip_address(value.strip()))
    except ValueError:
        return None


def client_ip(request: Request) -> str:
    """Return the client IP, trusting nginx X-Real-IP only when configured."""
    if settings.TRUST_PROXY_HEADERS:
        proxied = _parse_ip(request.headers.get("x-real-ip"))
        if proxied:
            return proxied
    return request.client.host if request.client else "unknown"
