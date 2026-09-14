"""Add scheduled-effective metadata for governed Agent lifecycle candidates.

Revision ID: 0027_agent_lifecycle_effective_from
Revises: 0026_agent_run_idempotency_ref
Create Date: 2026-09-14
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0027_agent_lifecycle_effective_from"
down_revision = "0026_agent_run_idempotency_ref"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 既有工作流候选不需要安排生效时间，因此保持 NULL；Agent 候选由服务端解释。
    op.add_column(
        "agent_release_candidate",
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("agent_release_candidate", "effective_from")
