"""Create the minimum persisted administrator identity table.

Revision ID: 0001_auth_foundation
Revises:
Create Date: 2026-08-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_auth_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_user",
        sa.Column("user_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("login_name", sa.String(length=64), nullable=False),
        sa.Column("password_hash", sa.String(length=512), nullable=False),
        sa.Column("account_state", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("account_state IN ('active', 'disabled')", name="ck_app_user_account_state"),
        sa.PrimaryKeyConstraint("user_id"),
        sa.UniqueConstraint("login_name"),
    )


def downgrade() -> None:
    op.drop_table("app_user")
