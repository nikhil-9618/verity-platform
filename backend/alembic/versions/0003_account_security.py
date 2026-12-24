"""account security: email verification, one-time tokens, email delivery, challenge hashing

Revision ID: 0003_account_security
Revises: 0002_audit_immutability
Create Date: 2026-12-22
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_account_security"
down_revision = "0002_audit_immutability"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- users: email ownership ---
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
    # Accounts created before this release keep the access they already had.
    # New registrations start unverified. The bootstrap admin is verified at creation.
    op.execute("UPDATE users SET email_verified = TRUE, email_verified_at = CURRENT_TIMESTAMP WHERE email_verified = FALSE")

    # --- one-time tokens (email verification and password reset) ---
    op.create_table(
        "one_time_tokens",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("request_ip", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("purpose IN ('EMAIL_VERIFICATION','PASSWORD_RESET')", name="ck_token_purpose"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_one_time_token_hash"),
    )
    op.create_index("ix_one_time_tokens_user_id", "one_time_tokens", ["user_id"])
    op.create_index("ix_one_time_tokens_purpose", "one_time_tokens", ["purpose"])
    op.create_index("ix_one_time_tokens_expires_at", "one_time_tokens", ["expires_at"])
    op.create_index("ix_token_user_purpose", "one_time_tokens", ["user_id", "purpose"])

    # --- delivery attempts (never contains tokens or message bodies) ---
    op.create_table(
        "email_deliveries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("recipient_masked", sa.String(length=255), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("provider_message_id", sa.String(length=128), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_email_deliveries_user_id", "email_deliveries", ["user_id"])
    op.create_index("ix_email_deliveries_purpose", "email_deliveries", ["purpose"])
    op.create_index("ix_email_delivery_created", "email_deliveries", ["created_at"])

    # --- verification sessions: challenge delivery state ---
    with op.batch_alter_table("verification_sessions") as batch:
        batch.add_column(sa.Column("challenge_delivery", sa.String(length=16), nullable=True))
        batch.add_column(sa.Column("challenge_delivery_status", sa.String(length=24), nullable=True))
        batch.add_column(sa.Column("challenge_delivered_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("challenge_recipient_masked", sa.String(length=255), nullable=True))
    op.execute(
        "UPDATE verification_sessions SET challenge_delivery = 'MANUAL', "
        "challenge_delivery_status = 'NOT_DELIVERED' "
        "WHERE verification_method = 'CHALLENGE_RESPONSE' AND challenge_delivery IS NULL"
    )

    # The old API returned the plain-text challenge on every read. Expire the
    # sessions that were opened with that weakness and remove the values.
    op.execute(
        "UPDATE verification_sessions SET status = 'EXPIRED', "
        "verification_note = 'Expired by the account security migration because the old challenge value was exposed.', "
        "challenge_code = NULL, challenge_hash = NULL, challenge_salt = NULL "
        "WHERE status = 'PENDING' AND challenge_code IS NOT NULL"
    )
    op.execute("UPDATE verification_sessions SET challenge_code = NULL WHERE challenge_code IS NOT NULL")


def downgrade() -> None:
    op.execute("UPDATE verification_sessions SET challenge_code = NULL WHERE challenge_code IS NOT NULL")
    with op.batch_alter_table("verification_sessions") as batch:
        batch.drop_column("challenge_recipient_masked")
        batch.drop_column("challenge_delivered_at")
        batch.drop_column("challenge_delivery_status")
        batch.drop_column("challenge_delivery")

    op.drop_index("ix_email_delivery_created", table_name="email_deliveries")
    op.drop_index("ix_email_deliveries_purpose", table_name="email_deliveries")
    op.drop_index("ix_email_deliveries_user_id", table_name="email_deliveries")
    op.drop_table("email_deliveries")

    op.drop_index("ix_token_user_purpose", table_name="one_time_tokens")
    op.drop_index("ix_one_time_tokens_expires_at", table_name="one_time_tokens")
    op.drop_index("ix_one_time_tokens_purpose", table_name="one_time_tokens")
    op.drop_index("ix_one_time_tokens_user_id", table_name="one_time_tokens")
    op.drop_table("one_time_tokens")

    with op.batch_alter_table("users") as batch:
        batch.drop_column("email_verified_at")
        batch.drop_column("email_verified")
