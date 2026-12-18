#!/usr/bin/env python3
"""Create an ADMIN account, or promote an existing account to ADMIN.

Usage:
  .venv/bin/python scripts/create_admin.py --email admin@example.com --full-name "Admin"
  .venv/bin/python scripts/create_admin.py --email existing@example.com --promote

If --password is omitted, the password is read securely from the terminal.
The password must satisfy the application's password policy and is hashed with Argon2id.
"""
from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (str(ROOT / "backend"), str(ROOT)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from sqlalchemy import select  # noqa: E402

from app.core.security import hash_password, normalize_email, validate_password_strength  # noqa: E402
from app.database.init_db import create_tables, seed_roles  # noqa: E402
from app.database.session import SessionLocal  # noqa: E402
from app.models.entities import Role, User  # noqa: E402
from app.services.audit import write_audit  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Create or promote an ADMIN user")
    parser.add_argument("--email", required=True)
    parser.add_argument("--full-name", default="Administrator")
    parser.add_argument("--password", help="Omit to be prompted securely")
    parser.add_argument("--promote", action="store_true", help="Promote an existing user instead of failing")
    parser.add_argument("--no-create-tables", action="store_true", help="Do not create missing tables (use with Alembic)")
    args = parser.parse_args()

    email = normalize_email(args.email)
    if "@" not in email:
        print("error: a valid email address is required", file=sys.stderr)
        return 2

    db = SessionLocal()
    try:
        if not args.no_create_tables:
            create_tables()
        seed_roles(db)
        admin_role = db.execute(select(Role).where(Role.name == "ADMIN")).scalar_one()
        existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()

        if existing is not None:
            if not args.promote:
                print(f"error: user {email} already exists; use --promote to change its role to ADMIN", file=sys.stderr)
                return 1
            previous_role = existing.role.name if existing.role else None
            existing.role_id = admin_role.id
            existing.role = admin_role
            existing.is_active = True
            existing.token_version += 1
            write_audit(db, "admin.user_promoted_cli", "user", existing.id, existing.id, {"previous_role": previous_role, "role": "ADMIN"})
            db.commit()
            print(f"promoted {email} to ADMIN (id={existing.id}). Existing sessions were revoked.")
            return 0

        password = args.password
        if not password:
            password = getpass.getpass("Password for the new admin: ")
            if password != getpass.getpass("Repeat password: "):
                print("error: passwords do not match", file=sys.stderr)
                return 2
        problems = validate_password_strength(password)
        if problems:
            print("error: weak password: " + " ".join(problems), file=sys.stderr)
            return 2

        user = User(
            email=email,
            password_hash=hash_password(password),
            full_name=args.full_name.strip() or "Administrator",
            role_id=admin_role.id,
            role=admin_role,
            is_active=True,
            token_version=1,
        )
        db.add(user)
        db.flush()
        write_audit(db, "admin.user_created_cli", "user", user.id, user.id, {"role": "ADMIN"})
        db.commit()
        print(f"created ADMIN user {email} (id={user.id})")
        return 0
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
