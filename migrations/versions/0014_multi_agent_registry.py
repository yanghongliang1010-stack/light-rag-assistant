"""Persist versioned agent and workflow definitions.

Revision ID: 0014_multi_agent_registry
Revises: 0013_authorized_knowledge_base
Create Date: 2026-09-09
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0014_multi_agent_registry"
down_revision = "0013_authorized_knowledge_base"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_definition",
        sa.Column("definition_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("agent_key", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.String(length=512), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("version", sa.String(length=16), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("tool_names", sa.JSON(), nullable=False),
        sa.Column("model_policy", sa.String(length=32), nullable=False),
        sa.Column("can_delegate", sa.Boolean(), nullable=False),
        sa.Column("can_write", sa.Boolean(), nullable=False),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("agent_key", "version", name="uq_agent_definition_key_version"),
    )
    op.create_table(
        "workflow_definition",
        sa.Column("definition_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("workflow_key", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.String(length=512), nullable=False),
        sa.Column("version", sa.String(length=16), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("route_intents", sa.JSON(), nullable=False),
        sa.Column("steps", sa.JSON(), nullable=False),
        sa.Column("execution_mode", sa.String(length=32), nullable=False),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workflow_key", "version", name="uq_workflow_definition_key_version"),
    )


def downgrade() -> None:
    op.drop_table("workflow_definition")
    op.drop_table("agent_definition")
