"""Database creation, role seeding and optional bootstrap admin."""
from __future__ import annotations

import logging

from sqlalchemy import select

from app.core.config import settings
from app.core.security import hash_password, normalize_email, validate_password_strength
from app.database.base import Base
from app.database.session import SessionLocal, engine
from app.models.entities import Role, User

logger = logging.getLogger("app.init")

ROLE_DEFAULTS = [
    ("ADMIN", "Full access, user role management and audit verification"),
    ("ANALYST", "Upload, analyze media and run verification workflows"),
    ("VIEWER", "Read-only access to own records; cannot upload, analyze or start live streams"),
]


def create_tables() -> None:
    import app.models.entities  # noqa: F401  (register ORM models)

    Base.metadata.create_all(bind=engine)


def seed_roles(db=None) -> None:
    owns = db is None
    db = db or SessionLocal()
    try:
        for name, description in ROLE_DEFAULTS:
            existing = db.execute(select(Role).where(Role.name == name)).scalar_one_or_none()
            if existing is None:
                db.add(Role(name=name, description=description))
        if owns:
            db.commit()
        else:
            db.flush()
    finally:
        if owns:
            db.close()


def bootstrap_admin() -> None:
    email = normalize_email(settings.BOOTSTRAP_ADMIN_EMAIL or "")
    password = settings.BOOTSTRAP_ADMIN_PASSWORD or ""
    if not email or not password:
        return
    problems = validate_password_strength(password)
    if problems:
        logger.warning("BOOTSTRAP_ADMIN_PASSWORD is too weak; bootstrap admin was not created. %s", " ".join(problems))
        return
    db = SessionLocal()
    try:
        existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
        if existing is not None:
            return
        admin_role = db.execute(select(Role).where(Role.name == "ADMIN")).scalar_one_or_none()
        if admin_role is None:
            seed_roles(db)
            admin_role = db.execute(select(Role).where(Role.name == "ADMIN")).scalar_one_or_none()
        user = User(
            email=email,
            password_hash=hash_password(password),
            full_name="Administrator",
            role_id=admin_role.id,
            role=admin_role,
            is_active=True,
            token_version=1,
        )
        db.add(user)
        db.commit()
        logger.info("Bootstrap admin account created for %s", email)
    finally:
        db.close()
