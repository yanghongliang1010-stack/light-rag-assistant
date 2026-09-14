"""Persist the opaque per-run idempotency reference used by fixed graph retries.

Revision ID: 0026_agent_run_idempotency_ref
Revises: 0025_release_candidate_reviewed_contract_ref
Create Date: 2026-09-14
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0026_agent_run_idempotency_ref"
down_revision = "0025_release_candidate_reviewed_contract_ref"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 历史运行没有可信原始轮次键，保持 NULL；不从会话或正文反推。
    op.add_column("agent_run", sa.Column("idempotency_ref", sa.String(length=24), nullable=True))


def downgrade() -> None:
    op.drop_column("agent_run", "idempotency_ref")
