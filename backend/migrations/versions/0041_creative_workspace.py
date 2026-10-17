"""Persist creative workspace and protected media, without altering business records."""

from alembic import op
import sqlalchemy as sa

revision = "0041_creative_workspace"
down_revision = "0040_external_sync"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "creative_workspace",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("body", sa.JSON(), nullable=False),
    )
    op.create_table(
        "creative_media",
        sa.Column("asset_id", sa.String(80), primary_key=True),
        sa.Column("mime", sa.String(80), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
    )
    op.create_table(
        "creative_definition_history",
        sa.Column("kind", sa.String(16), primary_key=True),
        sa.Column("reference", sa.String(80), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("snapshot", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("creative_definition_history")
    op.drop_table("creative_media")
    op.drop_table("creative_workspace")
