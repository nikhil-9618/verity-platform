"""secret-code login

Revision ID: 0005_login_codes
Revises: 0004_user_deletion
Create Date: 2026-12-25
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005_login_codes"
down_revision = "0004_user_deletion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("login_code", sa.String(length=4), nullable=True))
    op.create_index("ix_users_login_code", "users", ["login_code"], unique=True)

    # Keep the existing administrator able to sign in after email login is removed.
    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT u.id FROM users u JOIN roles r ON r.id = u.role_id "
            "WHERE r.name = 'ADMIN' AND u.deleted_at IS NULL ORDER BY u.id LIMIT 1"
        )
    ).fetchone()
    if row is not None:
        taken = bind.execute(
            sa.text("SELECT id FROM users WHERE login_code = 'ADMN'")
        ).fetchone()
        if taken is None:
            bind.execute(sa.text("UPDATE users SET login_code = 'ADMN' WHERE id = :id"), {"id": row[0]})


def downgrade() -> None:
    op.drop_index("ix_users_login_code", table_name="users")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("login_code")
