"""商品目录当前版本、编辑凭证和导入预览；与历史销量快照分开保存。"""

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Table,
    Uuid,
)

from app import import_models  # noqa: F401
from app.auth_bootstrap import metadata

catalog_head = Table(
    "catalog_head",
    metadata,
    Column("head_id", Integer, primary_key=True),
    Column("revision", Integer, nullable=False),
    CheckConstraint("revision >= 0", name="ck_catalog_head_revision"),
)
catalog_entry = Table(
    "catalog_entry",
    metadata,
    Column("product_key", Uuid(as_uuid=False), ForeignKey("product.product_key"), primary_key=True),
    Column("name", String(256), nullable=False),
    Column("category_name", String(128), nullable=False),
    Column("price", Numeric(18, 4), nullable=False),
    Column("status", String(64), nullable=False),
    Column("department_name", String(128), nullable=False),
    Column("description", String(2000), nullable=False),
    Column("row_version", Integer, nullable=False),
    Column("origin", String(16), nullable=False),
    Column(
        "origin_batch_id", Uuid(as_uuid=False), ForeignKey("import_batch.batch_id"), nullable=True
    ),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("price >= 0", name="ck_catalog_price_nonnegative"),
    CheckConstraint("row_version >= 1", name="ck_catalog_entry_revision"),
)
catalog_mutation = Table(
    "catalog_mutation",
    metadata,
    Column("mutation_key", String(64), primary_key=True),
    Column("request_hash", String(64), nullable=False),
    Column("product_key", Uuid(as_uuid=False), ForeignKey("product.product_key"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
catalog_change = Table(
    "catalog_change",
    metadata,
    Column("change_id", Uuid(as_uuid=False), primary_key=True),
    Column("product_key", Uuid(as_uuid=False), ForeignKey("product.product_key"), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("row_version", Integer, nullable=False),
    Column("actor_user_id", Uuid(as_uuid=False), ForeignKey("app_user.user_id"), nullable=False),
    Column("action", String(16), nullable=False),
    Column("changed_fields", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
catalog_preview = Table(
    "catalog_preview",
    metadata,
    Column("preview_id", Uuid(as_uuid=False), primary_key=True),
    Column("actor_user_id", Uuid(as_uuid=False), ForeignKey("app_user.user_id"), nullable=False),
    Column("source_system", String(64), nullable=False),
    Column("file_sha256", String(64), nullable=False),
    Column("source_export_id", String(128), nullable=False),
    Column("base_revision", Integer, nullable=False),
    Column("field_names", JSON, nullable=False),
    Column("counts", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)
catalog_import_plan = Table(
    "catalog_import_plan",
    metadata,
    Column("batch_id", Uuid(as_uuid=False), ForeignKey("import_batch.batch_id"), primary_key=True),
    Column(
        "preview_id", Uuid(as_uuid=False), ForeignKey("catalog_preview.preview_id"), nullable=False
    ),
    Column("base_revision", Integer, nullable=False),
    Column("field_names", JSON, nullable=False),
    Column("counts", JSON, nullable=False),
    Column("product_keys", JSON, nullable=False),
)
CATALOG_TABLES = (
    catalog_head,
    catalog_entry,
    catalog_mutation,
    catalog_change,
    catalog_preview,
    catalog_import_plan,
)
