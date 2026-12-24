"""Password hashing, JWT tokens and short-lived signed file tokens."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import settings
from app.core.timeutil import in_days, utcnow

# Argon2id parameters (memory in KiB).
_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, salt_len=16)


@dataclass
class TokenError(Exception):
    message: str = "Invalid token"

    def __str__(self) -> str:
        return self.message


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def validate_password_strength(password: str) -> list[str]:
    problems: list[str] = []
    if len(password) < 12:
        problems.append("Password must be at least 12 characters long.")
    if not any(c.islower() for c in password):
        problems.append("Password must contain a lowercase letter.")
    if not any(c.isupper() for c in password):
        problems.append("Password must contain an uppercase letter.")
    if not any(c.isdigit() for c in password):
        problems.append("Password must contain a digit.")
    return problems


def _encode(payload: dict[str, Any]) -> str:
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_access_token(user_id: int, role: str, token_version: int) -> tuple[str, int]:
    expires_in = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    now = utcnow()
    token = _encode(
        {
            "type": "access",
            "sub": str(user_id),
            "role": role,
            "tv": token_version,
            "iat": int(now.timestamp()),
            "exp": int((now.timestamp() + expires_in)),
            "jti": secrets.token_urlsafe(12),
        }
    )
    return token, expires_in


def create_refresh_token(user_id: int, token_version: int, jti: str | None = None) -> tuple[str, str, datetime]:
    jti = jti or secrets.token_urlsafe(24)
    expires_at = in_days(settings.REFRESH_TOKEN_EXPIRE_DAYS)
    token = _encode(
        {
            "type": "refresh",
            "sub": str(user_id),
            "tv": token_version,
            "jti": jti,
            "iat": int(utcnow().timestamp()),
            "exp": int(expires_at.timestamp()),
        }
    )
    return token, jti, expires_at


def decode_token(token: str, expected_type: str | None = None) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("Invalid token") from exc
    if expected_type and payload.get("type") != expected_type:
        raise TokenError("Invalid token type")
    return payload


def create_file_token(scope: str, resource_id: int, owner_id: int) -> str:
    now = utcnow()
    return _encode(
        {
            "type": "file",
            "scope": scope,
            "rid": int(resource_id),
            "uid": int(owner_id),
            "iat": int(now.timestamp()),
            "exp": int((now.timestamp() + settings.MEDIA_URL_TTL_SECONDS)),
            "jti": secrets.token_urlsafe(8),
        }
    )


def decode_file_token(token: str, scope: str, resource_id: int) -> dict[str, Any]:
    payload = decode_token(token, expected_type="file")
    if payload.get("scope") != scope or int(payload.get("rid", -1)) != int(resource_id):
        raise TokenError("File token does not match this resource")
    return payload


def new_enrollment_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    groups = ["".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(2)]
    return "ENR-" + "-".join(groups)


def new_challenge_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "CH-" + "".join(secrets.choice(alphabet) for _ in range(6))


def new_callback_reference() -> str:
    return "CB-" + "".join(secrets.choice("0123456789") for _ in range(6))


def hash_one_time_code(code: str, salt_hex: str) -> str:
    salt = bytes.fromhex(salt_hex)
    return hashlib.pbkdf2_hmac("sha256", code.strip().upper().encode("utf-8"), salt, 80_000).hex()


def new_salt() -> str:
    return secrets.token_hex(16)


def verify_one_time_code(code: str, salt_hex: str, expected_hash: str) -> bool:
    try:
        candidate = hash_one_time_code(code, salt_hex)
    except ValueError:
        return False
    return hmac.compare_digest(candidate, expected_hash)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def new_url_token(nbytes: int = 32) -> str:
    """Create a random, URL-safe, single-use token."""
    return secrets.token_urlsafe(nbytes)


def hash_url_token(token: str) -> str:
    """Keyed hash of a one-time token. Only this value is stored."""
    key = settings.SECRET_KEY.encode("utf-8")
    return hmac.new(key, token.strip().encode("utf-8"), hashlib.sha256).hexdigest()


def mask_email(value: str) -> str:
    """Show just enough of an address to identify it, never the full value."""
    address = (value or "").strip()
    if "@" not in address:
        return _mask_identifier(address)
    local, domain = address.split("@", 1)
    if len(local) <= 2:
        masked_local = "*" * max(1, len(local))
    else:
        masked_local = local[0] + "*" * (len(local) - 2) + local[-1]
    return f"{masked_local}@{domain}"


def _mask_identifier(value: str) -> str:
    if len(value) <= 4:
        return "****"
    return value[:2] + "*" * max(3, len(value) - 4) + value[-2:]


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def shasum_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()
