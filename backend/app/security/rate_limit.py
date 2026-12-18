"""Rate limiting with Redis in shared deployments and an in-memory fallback."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.core.config import settings


class MemoryRateLimiter:
    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            q = self._events[key]
            cutoff = now - window_seconds
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry = max(1, int(window_seconds - (now - q[0])))
                return False, retry
            q.append(now)
            return True, 0


_memory = MemoryRateLimiter()
_redis_client = None
_redis_checked = False
_redis_lock = threading.Lock()


def _get_redis():
    global _redis_client, _redis_checked
    if _redis_checked:
        return _redis_client
    with _redis_lock:
        if _redis_checked:
            return _redis_client
        _redis_checked = True
        try:
            import redis

            client = redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=0.3, socket_timeout=0.3)
            client.ping()
            _redis_client = client
        except Exception:
            _redis_client = None
    return _redis_client


def allow_request(key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
    client = _get_redis()
    if client is not None:
        try:
            bucket = f"ratelimit:{key}:{int(time.time() // window_seconds)}"
            count = client.incr(bucket)
            if count == 1:
                client.expire(bucket, window_seconds + 1)
            if int(count) > limit:
                return False, window_seconds
            return True, 0
        except Exception:
            pass
    return _memory.allow(key, limit, window_seconds)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def enforce_rate_limit(request: Request, scope: str, limit: int | None = None, window_seconds: int = 60) -> None:
    lim = limit if limit is not None else settings.RATE_LIMIT_PER_MINUTE
    if lim <= 0:
        return
    ok, retry = allow_request(f"{scope}:{client_ip(request)}", lim, window_seconds)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Try again later.",
            headers={"Retry-After": str(retry)},
        )


def reset_rate_limiter_for_tests() -> None:
    global _redis_checked, _redis_client
    _redis_checked = True
    _redis_client = None
    with _memory._lock:
        _memory._events.clear()
