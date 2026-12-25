"""soft-delete markers for erased accounts

Revision ID: 0004_user_deletion
Revises: 0003_account_security
Create Date: 2026-12-25
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_user_deletion"
down_revision = "0003_account_security"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_users_deleted_at", "users", ["deleted_at"])


def downgrade() -> None:
    op.drop_index("ix_users_deleted_at", table_name="users")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("deleted_at")
