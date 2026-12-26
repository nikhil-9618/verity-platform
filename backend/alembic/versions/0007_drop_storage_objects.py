"""drop the database copy of media

Revision ID: 0007_drop_storage_objects
Revises: 0006_storage_objects
Create Date: 2026-12-26
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007_drop_storage_objects"
down_revision = "0006_storage_objects"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Uploads and evidence are deleted right after each analysis, so the
    # database no longer keeps a copy of them.
    op.execute(sa.text("DROP TABLE IF EXISTS storage_objects"))


def downgrade() -> None:
    op.create_table(
        "storage_objects",
        sa.Column("key", sa.String(length=512), primary_key=True),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
