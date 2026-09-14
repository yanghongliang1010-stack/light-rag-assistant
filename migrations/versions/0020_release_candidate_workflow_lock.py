"""Lock release candidates to the reviewed workflow definition revision.

Revision ID: 0020_release_candidate_workflow_lock
Revises: 0019_assistant_feedback
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0020_release_candidate_workflow_lock"
down_revision = "0019_assistant_feedback"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Keep already-applied release-governance migrations immutable."""
    op.add_column(
        "agent_release_candidate",
        sa.Column("workflow_row_version", sa.Integer(), nullable=False, server_default="1"),
    )


def downgrade() -> None:
    op.drop_column("agent_release_candidate", "workflow_row_version")
