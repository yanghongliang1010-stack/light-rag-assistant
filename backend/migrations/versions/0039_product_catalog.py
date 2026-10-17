"""Add independently versioned catalogue and guarded import previews.

Schema definitions are frozen here; future migrations must not change this file.
"""

from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "0039_product_catalog"
down_revision = "0038_user_registration"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("product_snapshot") as batch:
        batch.add_column(
            sa.Column("description", sa.String(2000), nullable=False, server_default="")
        )
    op.create_table(
        "catalog_head",
        sa.Column("head_id", sa.Integer(), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.CheckConstraint("revision >= 0", name="ck_catalog_head_revision"),
    )
    op.create_table(
        "catalog_entry",
        sa.Column(
            "product_key",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("product.product_key"),
            primary_key=True,
        ),
        sa.Column("name", sa.String(256), nullable=False),
        sa.Column("category_name", sa.String(128), nullable=False),
        sa.Column("price", sa.Numeric(18, 4), nullable=False),
        sa.Column("status", sa.String(64), nullable=False),
        sa.Column("department_name", sa.String(128), nullable=False),
        sa.Column("description", sa.String(2000), nullable=False),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.Column("origin", sa.String(16), nullable=False),
        sa.Column(
            "origin_batch_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("import_batch.batch_id"),
            nullable=True,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("price >= 0", name="ck_catalog_price_nonnegative"),
        sa.CheckConstraint("row_version >= 1", name="ck_catalog_entry_revision"),
    )
    op.create_table(
        "catalog_mutation",
        sa.Column("mutation_key", sa.String(64), primary_key=True),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column(
            "product_key",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("product.product_key"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "catalog_change",
        sa.Column("change_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column(
            "product_key",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("product.product_key"),
            nullable=False,
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.Column(
            "actor_user_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("app_user.user_id"),
            nullable=False,
        ),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("changed_fields", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "catalog_preview",
        sa.Column("preview_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column(
            "actor_user_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("app_user.user_id"),
            nullable=False,
        ),
        sa.Column("source_system", sa.String(64), nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("source_export_id", sa.String(128), nullable=False),
        sa.Column("base_revision", sa.Integer(), nullable=False),
        sa.Column("field_names", sa.JSON(), nullable=False),
        sa.Column("counts", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "catalog_import_plan",
        sa.Column(
            "batch_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("import_batch.batch_id"),
            primary_key=True,
        ),
        sa.Column(
            "preview_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("catalog_preview.preview_id"),
            nullable=False,
        ),
        sa.Column("base_revision", sa.Integer(), nullable=False),
        sa.Column("field_names", sa.JSON(), nullable=False),
        sa.Column("counts", sa.JSON(), nullable=False),
        sa.Column("product_keys", sa.JSON(), nullable=False),
    )
    _initialize_published_products()


def _initialize_published_products():
    # Reflect this migration's actual schema, rather than import mutable application models.
    bind = op.get_bind()
    metadata = sa.MetaData()
    entry = sa.Table("catalog_entry", metadata, autoload_with=bind)
    change = sa.Table("catalog_change", metadata, autoload_with=bind)
    head = sa.Table("catalog_head", metadata, autoload_with=bind)
    snapshot = sa.Table("product_snapshot", metadata, autoload_with=bind)
    version = metadata.tables["data_version"]
    batch = metadata.tables["import_batch"]
    rows = bind.execute(
        sa.select(
            snapshot,
            version.c.published_at,
            version.c.origin_batch_id,
            batch.c.submitted_by_user_id,
        )
        .select_from(snapshot)
        .join(version, snapshot.c.data_version_id == version.c.data_version_id)
        .join(batch, version.c.origin_batch_id == batch.c.batch_id)
        .where(version.c.visibility_state == "published", version.c.retired_at.is_(None))
        .order_by(version.c.published_at)
    ).mappings()
    has_products = False
    for row in rows:
        has_products = True
        values = {
            "product_key": row["product_key"],
            "name": row["product_name"],
            "category_name": row["category_name"],
            "price": row["listed_price"],
            "status": row["product_status"],
            "department_name": row["department_name"],
            "description": row["description"],
            "row_version": 1,
            "origin": "import",
            "origin_batch_id": row["origin_batch_id"],
            "updated_at": row["published_at"],
        }
        bind.execute(entry.insert().values(**values))
        bind.execute(
            change.insert().values(
                change_id=uuid4() if bind.dialect.name == "postgresql" else uuid4().hex,
                product_key=row["product_key"],
                revision=1,
                row_version=1,
                actor_user_id=row["submitted_by_user_id"],
                action="create",
                changed_fields=[
                    "name",
                    "category_name",
                    "price",
                    "status",
                    "department_name",
                    "description",
                ],
                created_at=row["published_at"] or datetime.now(UTC),
            )
        )
    bind.execute(head.insert().values(head_id=1, revision=int(has_products)))


def downgrade():
    for name in (
        "catalog_import_plan",
        "catalog_preview",
        "catalog_change",
        "catalog_mutation",
        "catalog_entry",
        "catalog_head",
    ):
        op.drop_table(name)
    with op.batch_alter_table("product_snapshot") as batch:
        batch.drop_column("description")
