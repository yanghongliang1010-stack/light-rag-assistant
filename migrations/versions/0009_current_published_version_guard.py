"""Guard current formal query versions from unfinished imports.

Revision ID: 0009_current_published_version_guard
Revises: 0008_import_quarantine_reports
Create Date: 2026-08-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009_current_published_version_guard"
down_revision = "0008_import_quarantine_reports"
branch_labels = None
depends_on = None

_CURRENT_PUBLISHED_VERSION_PREDICATE = "visibility_state = 'published' AND retired_at IS NULL"
_PUBLISHED_TIMESTAMP_PREDICATE = (
    "(visibility_state = 'published' AND published_at IS NOT NULL) "
    "OR (visibility_state != 'published' AND published_at IS NULL)"
)


def upgrade() -> None:
    with op.batch_alter_table("data_version") as batch:
        batch.create_check_constraint(
            "ck_data_version_published_timestamp", _PUBLISHED_TIMESTAMP_PREDICATE
        )
    op.create_index(
        "uq_data_version_one_current_published_source",
        "data_version",
        ["source_system"],
        unique=True,
        postgresql_where=sa.text(_CURRENT_PUBLISHED_VERSION_PREDICATE),
        sqlite_where=sa.text(_CURRENT_PUBLISHED_VERSION_PREDICATE),
    )


def downgrade() -> None:
    op.drop_index("uq_data_version_one_current_published_source", table_name="data_version")
    with op.batch_alter_table("data_version") as batch:
        batch.drop_constraint("ck_data_version_published_timestamp", type_="check")
