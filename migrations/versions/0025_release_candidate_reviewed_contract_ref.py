"""Lock Agent release candidates to their reviewed evaluation and runtime contract.

Revision ID: 0025_release_candidate_reviewed_contract_ref
Revises: 0024_agent_run_execution_agent_key
Create Date: 2026-09-14
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0025_release_candidate_reviewed_contract_ref"
down_revision = "0024_agent_run_execution_agent_key"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 历史候选没有可重建的评测/运行合同，保留 NULL；运行时会拒绝复用它们的批准。
    op.add_column(
        "agent_release_candidate",
        sa.Column("reviewed_contract_ref", sa.String(length=96), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("agent_release_candidate", "reviewed_contract_ref")
