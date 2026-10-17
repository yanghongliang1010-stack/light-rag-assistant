# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0038_user_registration.py
# 模块职责：为工作区新用户保存验证邮箱、条款同意记录和限频验证码摘要。
# 主要流程：为 app_user 增加可空邮箱字段，创建验证码与限频表。
# 使用边界：不迁移现有用户数据；既有账号邮箱保持为空。
# =============================================================================
"""Add verified email registration fields and rate-limited challenges.

Revision ID: 0038_user_registration
Revises: 0037_import_delivery_leases
Create Date: 2026-10-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0038_user_registration"
down_revision = "0037_import_delivery_leases"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("app_user") as batch:
        batch.add_column(sa.Column("email", sa.String(length=320), nullable=True))
        batch.add_column(sa.Column("accepted_terms_version", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("accepted_terms_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_unique_constraint("uq_app_user_email", ["email"])

    op.create_table(
        "auth_registration_challenge",
        sa.Column("email_digest", sa.String(length=64), primary_key=True),
        sa.Column("code_digest", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("send_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("failed_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("send_count >= 1", name="ck_auth_registration_send_count"),
        sa.CheckConstraint("failed_attempts >= 0", name="ck_auth_registration_failed_attempts"),
    )
    op.create_index(
        "ix_auth_registration_challenge_expiry",
        "auth_registration_challenge",
        ["expires_at"],
    )
    op.create_table(
        "auth_registration_ip_limit",
        sa.Column("client_digest", sa.String(length=64), primary_key=True),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("send_count", sa.Integer(), nullable=False, server_default="1"),
        sa.CheckConstraint("send_count >= 1", name="ck_auth_registration_ip_send_count"),
    )


def downgrade() -> None:
    op.drop_table("auth_registration_ip_limit")
    op.drop_index(
        "ix_auth_registration_challenge_expiry", table_name="auth_registration_challenge"
    )
    op.drop_table("auth_registration_challenge")
    with op.batch_alter_table("app_user") as batch:
        batch.drop_constraint("uq_app_user_email", type_="unique")
        batch.drop_column("accepted_terms_at")
        batch.drop_column("accepted_terms_version")
        batch.drop_column("email")
