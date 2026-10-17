# =============================================================================
# QA Core 模块说明：backend/app/import_models.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""阶段 6 导入接收层的持久化对象。"""

from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.auth_bootstrap import metadata

IMPORT_STATES = ("pending", "validating", "processing", "indexing", "completed", "failed")
CURRENT_PUBLISHED_VERSION_PREDICATE = "visibility_state = 'published' AND retired_at IS NULL"

# 外部连接草稿只记录非敏感的接入计划；真实凭据须由未来独立授权服务保管。
import_connector_draft = Table(
    "import_connector_draft",
    metadata,
    Column("connector_draft_id", Uuid(as_uuid=False), primary_key=True),
    Column(
        "created_by_user_id",
        Uuid(as_uuid=False),
        ForeignKey("app_user.user_id"),
        nullable=False,
    ),
    Column("connector_key", String(64), nullable=False),
    Column("connection_name", String(128), nullable=False),
    Column("upload_profile_key", String(64), nullable=False),
    Column("sync_mode", String(32), nullable=False),
    Column("authorization_method", String(32), nullable=False),
    Column("resource_reference", String(128), nullable=False),
    Column("authorization_scope_ref", String(128), nullable=False),
    Column("schedule_key", String(32), nullable=False),
    Column("connection_state", String(32), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "sync_mode IN ('manual_export_csv', 'api_poll', 'webhook')",
        name="ck_import_connector_draft_sync_mode",
    ),
    CheckConstraint(
        "schedule_key IN ('manual', 'daily', 'hourly')",
        name="ck_import_connector_draft_schedule",
    ),
    CheckConstraint(
        "connection_state IN ('manual_export_ready', 'authorization_required')",
        name="ck_import_connector_draft_state",
    ),
    Index(
        "ix_import_connector_draft_owner_updated",
        "created_by_user_id",
        "updated_at",
    ),
)

import_batch = Table(
    "import_batch",
    metadata,
    Column("batch_id", Uuid(as_uuid=False), primary_key=True),
    Column(
        "submitted_by_user_id", Uuid(as_uuid=False), ForeignKey("app_user.user_id"), nullable=False
    ),
    Column("batch_type", String(32), nullable=False),
    Column("source_system", String(64), nullable=False),
    Column("source_export_id", String(128), nullable=False),
    Column("schema_version", String(64), nullable=False),
    Column("idempotency_key", String(64), nullable=False),
    Column("source_exported_at", DateTime(timezone=True), nullable=True),
    Column("received_at", DateTime(timezone=True), nullable=False),
    Column("time_basis", String(64), nullable=False),
    Column("timezone", String(64), nullable=True),
    Column("currency", String(16), nullable=True),
    Column("session_mode", String(32), nullable=False),
    Column("business_date_start", Date(), nullable=True),
    Column("business_date_end", Date(), nullable=True),
    Column("complete_snapshot", Boolean(), nullable=False),
    Column("previous_cursor", String(256), nullable=True),
    Column("current_cursor", String(256), nullable=True),
    Column("authorization_scope_ref", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "batch_type IN ('HISTORICAL_FULL', 'DAILY_CHANGESET', 'DAILY_PARTITION_SNAPSHOT')",
        name="ck_import_batch_type",
    ),
    CheckConstraint(
        "session_mode IN ('NO_SESSION', 'SESSION_LINKED')", name="ck_import_session_mode"
    ),
    UniqueConstraint("idempotency_key", name="uq_import_batch_idempotency_key"),
)

import_file = Table(
    "import_file",
    metadata,
    Column("import_file_id", Uuid(as_uuid=False), primary_key=True),
    Column("batch_id", Uuid(as_uuid=False), ForeignKey("import_batch.batch_id"), nullable=False),
    Column("entity_kind", String(32), nullable=False),
    Column("file_sha256", String(64), nullable=False),
    Column("storage_key", String(256), nullable=False),
    Column("storage_state", String(16), nullable=False),
    Column("quarantined_at", DateTime(timezone=True), nullable=True),
    Column("byte_size", Integer(), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("batch_id", "entity_kind", "file_sha256", name="uq_import_file_in_batch"),
    UniqueConstraint("storage_key", name="uq_import_file_storage_key"),
    CheckConstraint(
        "storage_state IN ('incoming', 'quarantined')", name="ck_import_file_storage_state"
    ),
)

import_failure_report = Table(
    "import_failure_report",
    metadata,
    Column("failure_report_id", Uuid(as_uuid=False), primary_key=True),
    Column("task_id", Uuid(as_uuid=False), ForeignKey("import_task.task_id"), nullable=False),
    Column("failure_code", String(64), nullable=False),
    Column("error_category", String(32), nullable=False),
    Column("user_message", String(256), nullable=False),
    Column("recommended_action", String(256), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("task_id", name="uq_import_failure_report_task"),
    CheckConstraint(
        "error_category IN ('data_privacy', 'input_integrity', 'data_format', "
        "'data_quality', 'import_contract')",
        name="ck_import_failure_report_category",
    ),
)

import_task = Table(
    "import_task",
    metadata,
    Column("task_id", Uuid(as_uuid=False), primary_key=True),
    Column("correlation_id", String(36), nullable=True),
    Column("batch_id", Uuid(as_uuid=False), ForeignKey("import_batch.batch_id"), nullable=False),
    Column("attempt_no", Integer(), nullable=False),
    Column("recovered_from_task_id", Uuid(as_uuid=False), ForeignKey("import_task.task_id")),
    Column("manifest_fingerprint", String(64), nullable=False),
    Column("task_type", String(32), nullable=False),
    Column("state", String(16), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("state_changed_at", DateTime(timezone=True), nullable=False),
    Column("claimed_at", DateTime(timezone=True), nullable=True),
    Column("claim_token", Uuid(as_uuid=False), nullable=True),
    Column("claim_expires_at", DateTime(timezone=True), nullable=True),
    Column("dispatch_state", String(16), nullable=False, server_default="queued"),
    Column("dispatch_attempts", Integer(), nullable=False, server_default="0"),
    Column("last_dispatch_at", DateTime(timezone=True), nullable=True),
    Column("dispatched_at", DateTime(timezone=True), nullable=True),
    Column("finished_at", DateTime(timezone=True), nullable=True),
    Column("failed_from_state", String(16), nullable=True),
    Column("failure_code", String(64), nullable=True),
    Column(
        "created_by_user_id", Uuid(as_uuid=False), ForeignKey("app_user.user_id"), nullable=False
    ),
    CheckConstraint(
        "state IN ('pending', 'validating', 'processing', 'indexing', 'completed', 'failed')",
        name="ck_import_task_state",
    ),
    CheckConstraint("task_type = 'INGEST_AND_PUBLISH'", name="ck_import_task_type"),
    CheckConstraint("attempt_no >= 1", name="ck_import_task_attempt_no"),
    CheckConstraint(
        "dispatch_state IN ('pending', 'dispatching', 'queued')",
        name="ck_import_task_dispatch_state",
    ),
    CheckConstraint("dispatch_attempts >= 0", name="ck_import_task_dispatch_attempts"),
    UniqueConstraint("batch_id", "attempt_no", name="uq_import_task_batch_attempt"),
    CheckConstraint("attempt_no <= 3", name="ck_import_task_attempt_no_upper"),
    Index(
        "uq_import_task_one_active_batch",
        "batch_id",
        unique=True,
        postgresql_where=text("state IN ('pending', 'validating', 'processing', 'indexing')"),
        sqlite_where=text("state IN ('pending', 'validating', 'processing', 'indexing')"),
    ),
)

import_task_checkpoint = Table(
    "import_task_checkpoint",
    metadata,
    Column("checkpoint_id", Uuid(as_uuid=False), primary_key=True),
    Column("task_id", Uuid(as_uuid=False), ForeignKey("import_task.task_id"), nullable=False),
    Column("checkpoint_key", String(64), nullable=False),
    Column("sequence_no", SmallInteger(), nullable=False),
    Column("input_fingerprint", String(64), nullable=False),
    Column("handler_version", String(64), nullable=False),
    Column("summary_json", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    Column("completed_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("task_id", "checkpoint_key", name="uq_import_checkpoint_task_key"),
    UniqueConstraint("task_id", "sequence_no", name="uq_import_checkpoint_task_sequence"),
)

data_version = Table(
    "data_version",
    metadata,
    Column("data_version_id", Uuid(as_uuid=False), primary_key=True),
    Column("version_key", String(128), nullable=False, unique=True),
    Column(
        "origin_batch_id",
        Uuid(as_uuid=False),
        ForeignKey("import_batch.batch_id"),
        nullable=False,
        unique=True,
    ),
    Column("schema_version", String(64), nullable=False),
    Column("source_system", String(64), nullable=False),
    Column("session_mode", String(32), nullable=False),
    Column("data_date_start", Date(), nullable=True),
    Column("data_date_end", Date(), nullable=True),
    Column("source_exported_at", DateTime(timezone=True), nullable=True),
    Column("received_at", DateTime(timezone=True), nullable=False),
    Column("visibility_state", String(16), nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=True),
    Column("retired_at", DateTime(timezone=True), nullable=True),
    Column("rejection_reason_code", String(64), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "visibility_state IN ('candidate', 'published', 'rejected', 'quarantined')",
        name="ck_data_version_visibility",
    ),
    CheckConstraint(
        "(visibility_state = 'published' AND published_at IS NOT NULL) "
        "OR (visibility_state != 'published' AND published_at IS NULL)",
        name="ck_data_version_published_timestamp",
    ),
    Index(
        "uq_data_version_one_current_published_source",
        "source_system",
        unique=True,
        postgresql_where=text(CURRENT_PUBLISHED_VERSION_PREDICATE),
        sqlite_where=text(CURRENT_PUBLISHED_VERSION_PREDICATE),
    ),
)

product = Table(
    "product",
    metadata,
    Column("product_key", Uuid(as_uuid=False), primary_key=True),
    Column("source_system", String(64), nullable=False),
    Column("source_product_id", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("retired_at", DateTime(timezone=True), nullable=True),
    UniqueConstraint("source_system", "source_product_id", name="uq_product_source_identity"),
)

product_snapshot = Table(
    "product_snapshot",
    metadata,
    Column("product_snapshot_id", Uuid(as_uuid=False), primary_key=True),
    Column(
        "data_version_id",
        Uuid(as_uuid=False),
        ForeignKey("data_version.data_version_id"),
        nullable=False,
    ),
    Column("product_key", Uuid(as_uuid=False), ForeignKey("product.product_key"), nullable=False),
    Column("product_name", String(256), nullable=False),
    Column("category_name", String(128), nullable=False),
    Column("listed_price", Numeric(18, 4), nullable=False),
    Column("product_status", String(64), nullable=False),
    Column("department_name", String(128), nullable=False),
    Column("description", String(2000), nullable=False, server_default=""),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("data_version_id", "product_key", name="uq_product_snapshot_version_product"),
)

order_detail_fact = Table(
    "order_detail_fact",
    metadata,
    Column("order_detail_fact_id", Uuid(as_uuid=False), primary_key=True),
    Column(
        "data_version_id",
        Uuid(as_uuid=False),
        ForeignKey("data_version.data_version_id"),
        nullable=False,
    ),
    Column("source_order_detail_id", String(128), nullable=False),
    Column("source_order_id", String(128), nullable=False),
    Column("product_key", Uuid(as_uuid=False), ForeignKey("product.product_key"), nullable=False),
    Column("ordered_at_local", DateTime(timezone=False), nullable=False),
    Column("business_date", Date(), nullable=False),
    Column("order_status", String(64), nullable=False),
    Column("is_formal_sales_status", Boolean(), nullable=False),
    Column("item_quantity", Integer(), nullable=False),
    Column("original_unit_price", Numeric(18, 4), nullable=False),
    Column("gross_sales_amount", Numeric(18, 4), nullable=False),
    Column("discount_amount", Numeric(18, 4), nullable=False),
    Column("recorded_sales_amount", Numeric(18, 4), nullable=False),
    Column("recorded_profit_amount", Numeric(18, 4), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "data_version_id", "source_order_detail_id", name="uq_order_fact_version_source_detail"
    ),
)

# 受控手动库存快照：以批次数据版本隔离，只有完整 Worker 校验和原子发布后才可见。
# 不假设商品主表一定在同批次到达，因此保留来源商品编号作为稳定连接键。
inventory_snapshot_fact = Table(
    "inventory_snapshot_fact",
    metadata,
    Column("inventory_snapshot_fact_id", Uuid(as_uuid=False), primary_key=True),
    Column(
        "data_version_id",
        Uuid(as_uuid=False),
        ForeignKey("data_version.data_version_id"),
        nullable=False,
    ),
    Column("source_product_id", String(128), nullable=False),
    Column("snapshot_at_local", DateTime(timezone=False), nullable=False),
    Column("business_date", Date(), nullable=False),
    Column("available_stock", Integer(), nullable=False),
    Column("locked_stock", Integer(), nullable=False),
    Column("in_transit_stock", Integer(), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "data_version_id",
        "source_product_id",
        name="uq_inventory_snapshot_version_product",
    ),
    CheckConstraint("available_stock >= 0", name="ck_inventory_available_stock_non_negative"),
    CheckConstraint("locked_stock >= 0", name="ck_inventory_locked_stock_non_negative"),
    CheckConstraint("in_transit_stock >= 0", name="ck_inventory_in_transit_stock_non_negative"),
)

# 阶段 14：多业务域事实表（财务报销单 / 销售线索商机 / 客服退款单）。
# 与 order_detail_fact 同约定：data_version_id 归属版本、source_*_id 来源自然键、
# 金额 Numeric(18,4)、业务日期列、唯一键 (data_version_id, source_*_id)。
expense_detail_fact = Table(
    "expense_detail_fact",
    metadata,
    Column("expense_detail_fact_id", Uuid(as_uuid=False), primary_key=True),
    Column(
        "data_version_id",
        Uuid(as_uuid=False),
        ForeignKey("data_version.data_version_id"),
        nullable=False,
    ),
    Column("source_expense_id", String(128), nullable=False),
    Column("expense_category", String(64), nullable=False),
    Column("department_name", String(128), nullable=False),
    Column("expense_status", String(64), nullable=False),
    Column("is_formal_expense_status", Boolean(), nullable=False),
    Column("applied_at_local", DateTime(timezone=False), nullable=False),
    Column("business_date", Date(), nullable=False),
    Column("recorded_expense_amount", Numeric(18, 4), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "data_version_id", "source_expense_id", name="uq_expense_fact_version_source_id"
    ),
)

lead_pipeline_fact = Table(
    "lead_pipeline_fact",
    metadata,
    Column("lead_pipeline_fact_id", Uuid(as_uuid=False), primary_key=True),
    Column(
        "data_version_id",
        Uuid(as_uuid=False),
        ForeignKey("data_version.data_version_id"),
        nullable=False,
    ),
    Column("source_lead_id", String(128), nullable=False),
    Column("lead_stage", String(64), nullable=False),
    Column("source_channel", String(64), nullable=False),
    Column("owner_region", String(64), nullable=False),
    Column("lead_status", String(64), nullable=False),
    Column("is_formal_lead_status", Boolean(), nullable=False),
    Column("created_at_local", DateTime(timezone=False), nullable=False),
    Column("business_date", Date(), nullable=False),
    Column("pipeline_amount", Numeric(18, 4), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("data_version_id", "source_lead_id", name="uq_lead_fact_version_source_id"),
)

refund_detail_fact = Table(
    "refund_detail_fact",
    metadata,
    Column("refund_detail_fact_id", Uuid(as_uuid=False), primary_key=True),
    Column(
        "data_version_id",
        Uuid(as_uuid=False),
        ForeignKey("data_version.data_version_id"),
        nullable=False,
    ),
    Column("source_refund_id", String(128), nullable=False),
    Column("source_order_id", String(128), nullable=False),
    Column("refund_status", String(64), nullable=False),
    Column("refund_reason_code", String(64), nullable=False),
    Column("applied_at_local", DateTime(timezone=False), nullable=False),
    Column("business_date", Date(), nullable=False),
    Column("refund_amount", Numeric(18, 4), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "data_version_id", "source_refund_id", name="uq_refund_fact_version_source_id"
    ),
)

# 授权知识与结构化事实分开版本化：文档内容只保存于受控数据库，不进入日志或 Git。
knowledge_document = Table(
    "knowledge_document",
    metadata,
    Column("knowledge_document_id", Uuid(as_uuid=False), primary_key=True),
    Column("source_name", String(256), nullable=False, unique=True),
    Column("document_kind", String(32), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("retired_at", DateTime(timezone=True), nullable=True),
    CheckConstraint(
        "document_kind IN ('PRODUCT_MATERIAL', 'POLICY', 'FAQ', 'SOP', 'METRIC_DEFINITION')",
        name="ck_knowledge_document_kind",
    ),
)

knowledge_document_version = Table(
    "knowledge_document_version",
    metadata,
    Column("document_version_id", Uuid(as_uuid=False), primary_key=True),
    Column(
        "knowledge_document_id",
        Uuid(as_uuid=False),
        ForeignKey("knowledge_document.knowledge_document_id"),
        nullable=False,
    ),
    Column("content_text", Text(), nullable=False),
    Column("content_blocks_json", JSON().with_variant(JSONB(), "postgresql"), nullable=True),
    Column("content_sha256", String(64), nullable=False),
    Column("content_md5", String(32), nullable=False),
    Column("authorization_scope_ref", String(128), nullable=False),
    Column("authorization_state", String(16), nullable=False),
    Column("effective_from", DateTime(timezone=True), nullable=False),
    Column("effective_until", DateTime(timezone=True), nullable=True),
    Column("external_processing_allowed", Boolean(), nullable=False, default=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("retired_at", DateTime(timezone=True), nullable=True),
    CheckConstraint(
        "authorization_state IN ('authorized', 'revoked')",
        name="ck_knowledge_document_version_authorization",
    ),
    UniqueConstraint(
        "knowledge_document_id",
        "content_sha256",
        name="uq_knowledge_document_version_content",
    ),
    Index("ix_knowledge_document_version_content_md5", "content_md5"),
)

knowledge_base_version = Table(
    "knowledge_base_version",
    metadata,
    Column("knowledge_base_version_id", Uuid(as_uuid=False), primary_key=True),
    Column("version_key", String(128), nullable=False, unique=True),
    Column("retrieval_contract_version", String(64), nullable=False),
    Column("index_manifest_sha256", String(64), nullable=False),
    Column("chunking_config_json", JSON().with_variant(JSONB(), "postgresql"), nullable=True),
    Column("visibility_state", String(16), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=True),
    Column("retired_at", DateTime(timezone=True), nullable=True),
    CheckConstraint(
        "visibility_state IN ('candidate', 'published', 'rejected')",
        name="ck_knowledge_base_version_visibility",
    ),
    CheckConstraint(
        "(visibility_state = 'published' AND published_at IS NOT NULL) "
        "OR (visibility_state != 'published' AND published_at IS NULL)",
        name="ck_knowledge_base_version_published_timestamp",
    ),
    Index(
        "uq_knowledge_base_version_one_current_published",
        "visibility_state",
        unique=True,
        postgresql_where=text("visibility_state = 'published' AND retired_at IS NULL"),
        sqlite_where=text("visibility_state = 'published' AND retired_at IS NULL"),
    ),
)

knowledge_base_member = Table(
    "knowledge_base_member",
    metadata,
    Column(
        "knowledge_base_version_id",
        Uuid(as_uuid=False),
        ForeignKey("knowledge_base_version.knowledge_base_version_id"),
        primary_key=True,
    ),
    Column(
        "document_version_id",
        Uuid(as_uuid=False),
        ForeignKey("knowledge_document_version.document_version_id"),
        primary_key=True,
    ),
    Column("member_position", SmallInteger(), nullable=False),
    UniqueConstraint(
        "knowledge_base_version_id",
        "member_position",
        name="uq_knowledge_base_member_position",
    ),
)

# 发布时生成的父子块与本地稀疏向量索引。子块才参与检索，父块只提供回答上下文。
# 向量 JSON 是本地 TF-IDF 稀疏权重，不是外部模型生成的语义 embedding。
knowledge_parent_chunk = Table(
    "knowledge_parent_chunk",
    metadata,
    Column(
        "knowledge_base_version_id",
        Uuid(as_uuid=False),
        ForeignKey("knowledge_base_version.knowledge_base_version_id"),
        primary_key=True,
    ),
    Column("parent_chunk_id", String(256), primary_key=True),
    Column(
        "document_version_id",
        Uuid(as_uuid=False),
        ForeignKey("knowledge_document_version.document_version_id"),
        nullable=False,
    ),
    Column("block_position", Integer(), nullable=False),
    Column("parent_position", Integer(), nullable=False),
    Column("content_kind", String(16), nullable=False),
    Column("content_text", Text(), nullable=False),
    Index(
        "ix_knowledge_parent_chunk_base_document",
        "knowledge_base_version_id",
        "document_version_id",
    ),
)

knowledge_child_chunk = Table(
    "knowledge_child_chunk",
    metadata,
    Column(
        "knowledge_base_version_id",
        Uuid(as_uuid=False),
        primary_key=True,
    ),
    Column("child_chunk_id", String(280), primary_key=True),
    Column("parent_chunk_id", String(256), nullable=False),
    Column(
        "document_version_id",
        Uuid(as_uuid=False),
        ForeignKey("knowledge_document_version.document_version_id"),
        nullable=False,
    ),
    Column("child_position", Integer(), nullable=False),
    Column("content_kind", String(16), nullable=False),
    Column("content_text", Text(), nullable=False),
    Column("vector_json", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    ForeignKeyConstraint(
        ["knowledge_base_version_id", "parent_chunk_id"],
        [
            "knowledge_parent_chunk.knowledge_base_version_id",
            "knowledge_parent_chunk.parent_chunk_id",
        ],
        name="fk_knowledge_child_chunk_parent",
    ),
    Index(
        "ix_knowledge_child_chunk_base_document",
        "knowledge_base_version_id",
        "document_version_id",
    ),
)

knowledge_vector_index = Table(
    "knowledge_vector_index",
    metadata,
    Column(
        "knowledge_base_version_id",
        Uuid(as_uuid=False),
        ForeignKey("knowledge_base_version.knowledge_base_version_id"),
        primary_key=True,
    ),
    Column("vectorizer_contract_version", String(64), nullable=False),
    Column("document_count", Integer(), nullable=False),
    Column(
        "document_frequency_json",
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
    ),
    CheckConstraint("document_count > 0", name="ck_knowledge_vector_index_document_count"),
)


agent_definition = Table(
    "agent_definition",
    metadata,
    Column("definition_id", Uuid(as_uuid=False), primary_key=True),
    Column("domain", String(32), nullable=False),
    Column("agent_key", String(64), nullable=False),
    Column("display_name", String(128), nullable=False),
    Column("description", String(512), nullable=False),
    Column("role", String(32), nullable=False),
    Column("version", String(16), nullable=False),
    Column("state", String(16), nullable=False),
    Column("tool_names", JSON, nullable=False),
    Column("skill_names", JSON, nullable=False),
    Column("model_policy", String(32), nullable=False),
    Column("can_delegate", Boolean, nullable=False),
    Column("can_write", Boolean, nullable=False),
    Column("row_version", Integer, nullable=False),
    # Agent 草稿的生效安排由发布候选记录；定义本身保持不可变，仅用于审计展示。
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("agent_key", "version", name="uq_agent_definition_key_version"),
)

workflow_definition = Table(
    "workflow_definition",
    metadata,
    Column("definition_id", Uuid(as_uuid=False), primary_key=True),
    Column("domain", String(32), nullable=False),
    Column("workflow_key", String(64), nullable=False),
    Column("display_name", String(128), nullable=False),
    Column("description", String(512), nullable=False),
    Column("version", String(16), nullable=False),
    Column("state", String(16), nullable=False),
    Column("route_intents", JSON, nullable=False),
    Column("steps", JSON, nullable=False),
    Column("execution_mode", String(32), nullable=False),
    Column("row_version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("workflow_key", "version", name="uq_workflow_definition_key_version"),
)


agent_run = Table(
    "agent_run",
    metadata,
    Column("run_id", Uuid(as_uuid=False), primary_key=True),
    Column("correlation_id", String(64), nullable=False),
    Column("workflow_key", String(64), nullable=False),
    Column("workflow_version", String(16), nullable=False),
    Column("route_intent", String(48), nullable=False),
    Column("execution_mode", String(32), nullable=False),
    Column("answer_mode", String(48), nullable=False),
    Column("reason_code", String(96), nullable=True),
    Column("run_state", String(16), nullable=False),
    Column("total_elapsed_ms", Integer, nullable=False),
    Column("model_called", Boolean, nullable=False),
    Column("prompt_tokens", Integer, nullable=True),
    Column("completion_tokens", Integer, nullable=True),
    # 阶段 15：仅白名单运行元数据；不保存正文、Prompt、工具参数或思维链。
    Column("parent_run_id", Uuid(as_uuid=False), nullable=True),
    Column("idempotency_ref", String(24), nullable=True),
    Column("release_ref", String(64), nullable=True),
    Column("execution_agent_key", String(64), nullable=True),
    Column("policy_ref", String(64), nullable=True),
    Column("skill_revisions", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    Column("tool_elapsed_ms", Integer, nullable=False),
    Column("retry_count", SmallInteger, nullable=False),
    Column("model_latency_ms", Integer, nullable=True),
    Column("token_status", String(16), nullable=False),
    Column("cost_status", String(16), nullable=False),
    Column("degraded_path", String(96), nullable=True),
    Column("runtime_ref", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

agent_run_step = Table(
    "agent_run_step",
    metadata,
    Column("step_run_id", Uuid(as_uuid=False), primary_key=True),
    Column("run_id", Uuid(as_uuid=False), ForeignKey("agent_run.run_id"), nullable=False),
    Column("step_key", String(64), nullable=False),
    Column("agent_key", String(64), nullable=False),
    Column("step_state", String(16), nullable=False),
    Column("elapsed_ms", Integer, nullable=False),
    Column("reason_code", String(96), nullable=True),
    Column("tool_name", String(64), nullable=True),
    Column("retry_count", SmallInteger, nullable=False),
    Column("position_no", Integer, nullable=False),
    UniqueConstraint("run_id", "position_no", name="uq_agent_run_step_position"),
)


chat_session_context = Table(
    "chat_session_context",
    metadata,
    Column("session_id", String(80), primary_key=True),
    Column("facts", JSON, nullable=False),
    Column("recent_turn_count", SmallInteger, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "recent_turn_count >= 0 AND recent_turn_count <= 8", name="ck_chat_context_turns"
    ),
)


# 阶段 15：发布候选只保存门禁与健康聚合，不保存问题、回答、Prompt 或工具参数。
agent_release_candidate = Table(
    "agent_release_candidate",
    metadata,
    Column("release_id", Uuid(as_uuid=False), primary_key=True),
    Column("workflow_key", String(64), nullable=False),
    Column("workflow_version", String(16), nullable=False),
    # 候选创建时锁定工作流定义行，批准后若草稿被替换/改写，必须重新走门禁。
    Column("workflow_row_version", Integer(), nullable=False),
    Column("state", String(32), nullable=False),
    Column("baseline_ref", String(96), nullable=False),
    # 评测快照、Agent/Skill/Tool/策略合同的安全指纹。旧候选没有可信指纹时不能复用批准。
    Column("reviewed_contract_ref", String(96), nullable=True),
    # 仅 Agent 生命周期候选可声明未来生效时间；未到时不能被灰度选择器采用。
    Column("effective_from", DateTime(timezone=True), nullable=True),
    Column("gate_summary", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    Column("approved_by_username", String(64), nullable=True),
    Column("approved_at", DateTime(timezone=True), nullable=True),
    Column("rollout_percent", SmallInteger(), nullable=False, server_default="0"),
    Column("stable_release_id", Uuid(as_uuid=False), nullable=True),
    Column("rollback_reason", String(96), nullable=True),
    Column("health_failure_count", Integer(), nullable=False, server_default="0"),
    Column("row_version", Integer(), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "state IN ('draft', 'evaluated', 'tool_checked', 'security_checked', "
        "'regression_checked', 'awaiting_approval', 'approved', 'canary', 'active', "
        "'superseded', 'rejected', 'rolled_back')",
        name="ck_agent_release_candidate_state",
    ),
    CheckConstraint("rollout_percent IN (0, 10, 25, 50, 100)", name="ck_agent_release_rollout"),
    CheckConstraint("health_failure_count >= 0", name="ck_agent_release_failure_count"),
    UniqueConstraint("workflow_key", "workflow_version", name="uq_agent_release_workflow_version"),
    Index("ix_agent_release_workflow_state", "workflow_key", "state"),
)


agent_release_event = Table(
    "agent_release_event",
    metadata,
    Column("event_id", Uuid(as_uuid=False), primary_key=True),
    Column(
        "release_id",
        Uuid(as_uuid=False),
        ForeignKey("agent_release_candidate.release_id"),
        nullable=False,
    ),
    Column("event_type", String(48), nullable=False),
    Column("reason_code", String(96), nullable=True),
    Column("metadata_json", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "event_type IN ('candidate_created', 'baseline_bootstrapped', 'agent_evaluated', "
        "'tool_permission_checked', 'security_checked', "
        "'regression_checked', 'approval_requested', 'approved', 'canary_started', "
        "'rollout_changed', 'promoted', 'health_passed', 'health_failed', 'rolled_back', 'rejected')",
        name="ck_agent_release_event_type",
    ),
    Index("ix_agent_release_event_release_created", "release_id", "created_at"),
)


# 阶段 15：反馈仅保留分类、状态和安全运行引用，不保存问题、回答、Prompt 或自由文本。
assistant_feedback = Table(
    "assistant_feedback",
    metadata,
    Column("feedback_id", Uuid(as_uuid=False), primary_key=True),
    Column("session_id", String(80), nullable=False),
    Column("agent_run_id", Uuid(as_uuid=False), ForeignKey("agent_run.run_id"), nullable=True),
    # 反馈关联必须由数据库和应用层共同保证，不能只依赖 API 查询校验。
    # question_execution 只保存版本凭证与结果元数据，不包含问答正文。
    Column(
        "execution_id",
        String(36),
        ForeignKey("question_execution.execution_id"),
        nullable=True,
    ),
    Column("feedback_kind", String(24), nullable=False),
    Column("category", String(32), nullable=False),
    Column("status", String(24), nullable=False),
    Column("created_by_username", String(64), nullable=False),
    Column("assigned_to_username", String(64), nullable=True),
    Column("resolution_code", String(64), nullable=True),
    Column("row_version", Integer(), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "feedback_kind IN ('helpful', 'needs_improvement')",
        name="ck_assistant_feedback_kind",
    ),
    CheckConstraint(
        "category IN ('answer_quality', 'routing', 'evidence', 'data_freshness', 'ui', 'other')",
        name="ck_assistant_feedback_category",
    ),
    CheckConstraint(
        "status IN ('open', 'in_review', 'resolved', 'dismissed')",
        name="ck_assistant_feedback_status",
    ),
    Index("ix_assistant_feedback_status_updated", "status", "updated_at"),
    Index("ix_assistant_feedback_session", "session_id"),
)


# P2.5：只记录固定维度、固定指标和安全引用的运行时间序列。任何问题、回答、
# Prompt、工具参数、业务值或用户标识都不属于该模型。
operational_metric_point = Table(
    "operational_metric_point",
    metadata,
    Column("point_id", Uuid(as_uuid=False), primary_key=True),
    Column("observed_at", DateTime(timezone=True), nullable=False),
    Column("dimension_type", String(16), nullable=False),
    Column("dimension_key", String(64), nullable=False),
    Column("metric_key", String(48), nullable=False),
    Column("metric_value", Integer(), nullable=False),
    Column("source_kind", String(24), nullable=False),
    CheckConstraint(
        "dimension_type IN ('agent', 'workflow', 'tool', 'release', 'system')",
        name="ck_operational_metric_dimension_type",
    ),
    CheckConstraint(
        "metric_key IN ('run_count', 'failure_count', 'degraded_count', 'step_count', "
        "'tool_call_count', 'tool_failure_count', 'feedback_helpful', "
        "'feedback_needs_improvement', 'release_health_passed', "
        "'release_health_failed')",
        name="ck_operational_metric_key",
    ),
    CheckConstraint("metric_value >= 0", name="ck_operational_metric_value"),
    CheckConstraint(
        "source_kind IN ('agent_run', 'feedback', 'release_health')",
        name="ck_operational_metric_source_kind",
    ),
    Index(
        "ix_operational_metric_dimension_time",
        "dimension_type",
        "dimension_key",
        "observed_at",
    ),
)


operational_alert = Table(
    "operational_alert",
    metadata,
    Column("alert_id", Uuid(as_uuid=False), primary_key=True),
    Column("alert_key", String(96), nullable=False, unique=True),
    Column("dimension_type", String(16), nullable=False),
    Column("dimension_key", String(64), nullable=False),
    Column("rule_key", String(48), nullable=False),
    Column("severity", String(8), nullable=False),
    Column("status", String(16), nullable=False),
    Column("occurrence_count", Integer(), nullable=False),
    Column("first_seen_at", DateTime(timezone=True), nullable=False),
    Column("last_seen_at", DateTime(timezone=True), nullable=False),
    Column("recovered_at", DateTime(timezone=True), nullable=True),
    Column("acknowledged_by_username", String(64), nullable=True),
    Column("row_version", Integer(), nullable=False),
    CheckConstraint(
        "dimension_type IN ('agent', 'workflow', 'tool', 'release', 'system')",
        name="ck_operational_alert_dimension_type",
    ),
    CheckConstraint(
        "rule_key IN ('ERROR_BUDGET_EXHAUSTED', 'RELEASE_HEALTH_FAILED')",
        name="ck_operational_alert_rule_key",
    ),
    CheckConstraint("severity IN ('P1', 'P2', 'P3')", name="ck_operational_alert_severity"),
    CheckConstraint(
        "status IN ('open', 'acknowledged', 'recovered')",
        name="ck_operational_alert_status",
    ),
    CheckConstraint("occurrence_count >= 1", name="ck_operational_alert_occurrence"),
    Index("ix_operational_alert_status_seen", "status", "last_seen_at"),
)


operational_improvement_candidate = Table(
    "operational_improvement_candidate",
    metadata,
    Column("candidate_id", Uuid(as_uuid=False), primary_key=True),
    Column("source_kind", String(24), nullable=False),
    Column("source_ref", String(96), nullable=False),
    Column("category", String(32), nullable=False),
    Column("regression_tag", String(64), nullable=False),
    Column("release_risk", String(16), nullable=False),
    Column("status", String(32), nullable=False),
    Column("approved_by_username", String(64), nullable=True),
    Column("baseline_ref", String(96), nullable=True),
    Column("row_version", Integer(), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "source_kind IN ('feedback', 'release_health', 'manual')",
        name="ck_operational_improvement_source_kind",
    ),
    CheckConstraint(
        "category IN ('answer_quality', 'routing', 'evidence', 'data_freshness', 'ui', "
        "'other', 'release_health')",
        name="ck_operational_improvement_category",
    ),
    CheckConstraint(
        "release_risk IN ('low', 'medium', 'high')",
        name="ck_operational_improvement_release_risk",
    ),
    CheckConstraint(
        "status IN ('proposed', 'approved_for_evaluation', 'included_in_baseline', 'dismissed')",
        name="ck_operational_improvement_status",
    ),
    UniqueConstraint("source_kind", "source_ref", name="uq_operational_improvement_source"),
    Index("ix_operational_improvement_status_updated", "status", "updated_at"),
)
