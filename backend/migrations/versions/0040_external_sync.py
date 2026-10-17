"""Persist external connection status and ingestion task references."""

import sqlalchemy as sa
from alembic import op

revision = "0040_external_sync"
down_revision = "0039_product_catalog"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "external_connection_state",
        sa.Column(
            "connection_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("import_connector_draft.connector_draft_id"),
            primary_key=True,
        ),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.Column("tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "last_task_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("import_task.task_id"),
            nullable=True,
        ),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(256), nullable=True),
        sa.Column("lease_token", sa.String(36), nullable=True),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "external_sync_record",
        sa.Column("sync_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column(
            "connection_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("import_connector_draft.connector_draft_id"),
            nullable=False,
        ),
        sa.Column(
            "task_id", sa.Uuid(as_uuid=False), sa.ForeignKey("import_task.task_id"), nullable=True
        ),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("remote_version", sa.String(64), nullable=True),
        sa.Column("summary", sa.JSON(), nullable=False),
        sa.Column("error", sa.String(256), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("external_sync_record")
    op.drop_table("external_connection_state")
