"""Database creation, role seeding and optional bootstrap admin."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.security import hash_password, normalize_email, validate_password_strength
from app.database.base import Base
from app.database.session import SessionLocal, engine
from app.models.entities import Role, User
from app.core.timeutil import utcnow
from app.services.audit import write_audit

logger = logging.getLogger("app.init")

ROLE_DEFAULTS = [
    ("ADMIN", "Full access, user role management and audit verification"),
    ("ANALYST", "Upload, analyze media and run verification workflows"),
    ("VIEWER", "Read-only access to own records; cannot upload, analyze or start live streams"),
]


def create_tables() -> None:
    import app.models.entities  # noqa: F401  (register ORM models)

    Base.metadata.create_all(bind=engine)


def _insert_ignore_conflicts(db, model, rows: list[dict], index_elements: list[str]) -> None:
    """Insert rows and skip duplicates so concurrent API workers can seed safely."""
    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as dialect_insert
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert as dialect_insert
    else:  # pragma: no cover - project supports SQLite and PostgreSQL only
        for row in rows:
            db.add(model(**row))
        return
    stmt = dialect_insert(model).values(rows).on_conflict_do_nothing(index_elements=index_elements)
    db.execute(stmt)


def seed_roles(db=None) -> None:
    owns = db is None
    db = db or SessionLocal()
    try:
        now = utcnow()
        rows = [{"name": name, "description": description, "created_at": now} for name, description in ROLE_DEFAULTS]
        _insert_ignore_conflicts(db, Role, rows, ["name"])
        if owns:
            db.commit()
        else:
            db.flush()
    finally:
        if owns:
            db.close()


def bootstrap_admin() -> None:
    """Create the first ADMIN once. Idempotent and never overwrites an account."""
    email = normalize_email(settings.BOOTSTRAP_ADMIN_EMAIL or "")
    password = settings.BOOTSTRAP_ADMIN_PASSWORD or ""
    if not email and not password:
        logger.warning(
            "No bootstrap admin configured (BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD are unset). "
            "No admin account was created. No default credentials exist."
        )
        return
    if not email or not password:
        logger.warning(
            "Bootstrap admin is incomplete: set both BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD. "
            "No admin account was created."
        )
        return
    problems = validate_password_strength(password)
    if problems:
        logger.warning("BOOTSTRAP_ADMIN_PASSWORD is too weak; bootstrap admin was not created. %s", " ".join(problems))
        return
    db = SessionLocal()
    try:
        existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
        if existing is not None:
            role_name = existing.role.name if existing.role else None
            if role_name == "ADMIN":
                logger.info("Bootstrap admin already exists for %s. Password and role were not changed.", email)
            else:
                logger.warning(
                    "BOOTSTRAP_ADMIN_EMAIL belongs to an existing account with role %s. "
                    "It was not promoted or modified. Use the admin API to change roles.",
                    role_name,
                )
            return
        admin_role = db.execute(select(Role).where(Role.name == "ADMIN")).scalar_one_or_none()
        if admin_role is None:
            seed_roles(db)
            admin_role = db.execute(select(Role).where(Role.name == "ADMIN")).scalar_one_or_none()
        # The account signs in with a secret code. Use ADMN when it is free so
        # the operator can sign in after the first deploy.
        code_taken = db.execute(select(User).where(User.login_code == "ADMN")).scalar_one_or_none()
        login_code = None if code_taken is not None else "ADMN"
        if login_code is None:
            logger.warning(
                "The code ADMN is already in use. The new bootstrap admin has no login code; set one before signing in."
            )
        user = User(
            email=email,
            login_code=login_code,
            password_hash=hash_password(password),
            full_name="Administrator",
            role_id=admin_role.id,
            is_active=True,
            token_version=1,
            # The bootstrap identity is trusted by the deployment operator.
            email_verified=True,
            email_verified_at=utcnow(),
        )
        try:
            with db.begin_nested():
                db.add(user)
                db.flush()
                write_audit(
                    db,
                    "admin.bootstrap_created",
                    "user",
                    user.id,
                    user.id,
                    {"role": "ADMIN", "email_verified": True, "source": "environment", "login_code": login_code},
                    None,
                    None,
                )
            db.commit()
            logger.info("Bootstrap admin account created for %s", email)
        except IntegrityError:
            db.rollback()
            logger.info("Bootstrap admin account already created by another process")
    finally:
        db.close()
