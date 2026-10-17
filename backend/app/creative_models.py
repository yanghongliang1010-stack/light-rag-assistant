"""创作共享工作区、受保护媒体与不可变定义历史。"""

from sqlalchemy import JSON, Column, Integer, LargeBinary, String, Table

from app.auth_bootstrap import metadata

creative_workspace = Table(
    "creative_workspace",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("revision", Integer, nullable=False),
    Column("body", JSON, nullable=False),
)
creative_media = Table(
    "creative_media",
    metadata,
    Column("asset_id", String(80), primary_key=True),
    Column("mime", String(80), nullable=False),
    Column("content", LargeBinary, nullable=False),
)
creative_definition_history = Table(
    "creative_definition_history",
    metadata,
    Column("kind", String(16), primary_key=True),
    Column("reference", String(80), primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("snapshot", JSON, nullable=False),
)
