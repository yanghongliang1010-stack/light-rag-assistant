"""外部连接运行状态和同步记录；配置复用已有连接草稿。"""

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, Table, Uuid

from app import import_models  # noqa: F401
from app.auth_bootstrap import metadata

external_connection_state = Table(
    "external_connection_state",
    metadata,
    Column(
        "connection_id",
        Uuid(as_uuid=False),
        ForeignKey("import_connector_draft.connector_draft_id"),
        primary_key=True,
    ),
    Column("state", String(32), nullable=False),
    Column("row_version", Integer, nullable=False),
    Column("tested_at", DateTime(timezone=True), nullable=True),
    Column("last_task_id", Uuid(as_uuid=False), ForeignKey("import_task.task_id"), nullable=True),
    Column("last_success_at", DateTime(timezone=True), nullable=True),
    Column("last_error", String(256), nullable=True),
    Column("lease_token", String(36), nullable=True),
    Column("lease_until", DateTime(timezone=True), nullable=True),
)
external_sync_record = Table(
    "external_sync_record",
    metadata,
    Column("sync_id", Uuid(as_uuid=False), primary_key=True),
    Column(
        "connection_id",
        Uuid(as_uuid=False),
        ForeignKey("import_connector_draft.connector_draft_id"),
        nullable=False,
    ),
    Column("task_id", Uuid(as_uuid=False), ForeignKey("import_task.task_id"), nullable=True),
    Column("state", String(32), nullable=False),
    Column("remote_version", String(64), nullable=True),
    Column("summary", JSON, nullable=False),
    Column("error", String(256), nullable=True),
    Column("started_at", DateTime(timezone=True), nullable=False),
)
