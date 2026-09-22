# =============================================================================
# QA Core 模块说明：backend/app/import_connector_drafts.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""外部数据源的非敏感连接草稿。

草稿只保存负责人已选择的来源、数据类型和接入计划；从不接收或保存 Token、密码、
Cookie、密钥、OAuth 回调信息，也绝不发起第三方网络请求。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.engine import Engine

from app.import_connectors import connector_definition, manual_upload_profile
from app.import_models import import_connector_draft

_RESOURCE_REFERENCE_PATTERN = re.compile(r"^[\w .:/#-]{1,128}$", re.UNICODE)
_FORBIDDEN_REFERENCE_MARKERS = ("token", "secret", "password", "cookie", "bearer", "api_key")


class ImportConnectorDraftError(ValueError):
    """稳定错误码；调用方不得把提交内容回显给页面或日志。"""


@dataclass(frozen=True)
class ImportConnectorDraftInput:
    connector_key: str
    connection_name: str
    upload_profile_key: str
    sync_mode: str
    authorization_method: str
    resource_reference: str
    authorization_scope_ref: str
    schedule_key: str


@dataclass(frozen=True)
class ImportConnectorDraftSummary:
    connector_draft_id: str
    connector_key: str
    connection_name: str
    upload_profile_key: str
    sync_mode: str
    authorization_method: str
    schedule_key: str
    connection_state: str
    created_at: datetime


class ImportConnectorDraftService:
    """持久化可审计但不含秘密或源数据的连接计划。"""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def create(
        self,
        *,
        user_id: str,
        draft: ImportConnectorDraftInput,
        now: datetime | None = None,
    ) -> ImportConnectorDraftSummary:
        connector = connector_definition(draft.connector_key)
        if connector is None:
            raise ImportConnectorDraftError("CONNECTOR_NOT_FOUND")
        connection_name = draft.connection_name.strip()
        authorization_scope_ref = draft.authorization_scope_ref.strip()
        if not connection_name:
            raise ImportConnectorDraftError("CONNECTION_NAME_REQUIRED")
        if not authorization_scope_ref:
            raise ImportConnectorDraftError("AUTHORIZATION_SCOPE_REQUIRED")
        if manual_upload_profile(draft.upload_profile_key) is None:
            raise ImportConnectorDraftError("UPLOAD_PROFILE_NOT_FOUND")
        if draft.authorization_method not in {item["key"] for item in connector["auth_methods"]}:
            raise ImportConnectorDraftError("AUTHORIZATION_METHOD_NOT_SUPPORTED")
        if draft.sync_mode not in {item["key"] for item in connector["sync_modes"]}:
            raise ImportConnectorDraftError("SYNC_MODE_NOT_SUPPORTED")
        if draft.schedule_key not in {item["key"] for item in connector["schedules"]}:
            raise ImportConnectorDraftError("SCHEDULE_NOT_SUPPORTED")
        resource_reference = _validated_resource_reference(draft.resource_reference)
        current_time = now or datetime.now(UTC)
        connection_state = (
            "manual_export_ready"
            if draft.sync_mode == "manual_export_csv"
            else "authorization_required"
        )
        connector_draft_id = str(uuid4())
        with self.engine.begin() as connection:
            connection.execute(
                import_connector_draft.insert().values(
                    connector_draft_id=connector_draft_id,
                    created_by_user_id=user_id,
                    connector_key=draft.connector_key,
                    connection_name=connection_name,
                    upload_profile_key=draft.upload_profile_key,
                    sync_mode=draft.sync_mode,
                    authorization_method=draft.authorization_method,
                    resource_reference=resource_reference,
                    authorization_scope_ref=authorization_scope_ref,
                    schedule_key=draft.schedule_key,
                    connection_state=connection_state,
                    created_at=current_time,
                    updated_at=current_time,
                )
            )
        return ImportConnectorDraftSummary(
            connector_draft_id=connector_draft_id,
            connector_key=draft.connector_key,
            connection_name=connection_name,
            upload_profile_key=draft.upload_profile_key,
            sync_mode=draft.sync_mode,
            authorization_method=draft.authorization_method,
            schedule_key=draft.schedule_key,
            connection_state=connection_state,
            created_at=current_time,
        )

    def list_for_user(self, *, user_id: str, limit: int = 20) -> list[ImportConnectorDraftSummary]:
        with self.engine.connect() as connection:
            rows = connection.execute(
                select(import_connector_draft)
                .where(import_connector_draft.c.created_by_user_id == user_id)
                .order_by(import_connector_draft.c.updated_at.desc())
                .limit(limit)
            ).mappings()
        return [
            ImportConnectorDraftSummary(
                connector_draft_id=row["connector_draft_id"],
                connector_key=row["connector_key"],
                connection_name=row["connection_name"],
                upload_profile_key=row["upload_profile_key"],
                sync_mode=row["sync_mode"],
                authorization_method=row["authorization_method"],
                schedule_key=row["schedule_key"],
                connection_state=row["connection_state"],
                created_at=_as_utc(row["created_at"]),
            )
            for row in rows
        ]


def _validated_resource_reference(value: str) -> str:
    normalized = value.strip()
    if not _RESOURCE_REFERENCE_PATTERN.fullmatch(normalized):
        raise ImportConnectorDraftError("RESOURCE_REFERENCE_INVALID")
    lowered = normalized.casefold()
    if any(marker in lowered for marker in _FORBIDDEN_REFERENCE_MARKERS):
        raise ImportConnectorDraftError("RESOURCE_REFERENCE_MAY_CONTAIN_SECRET")
    return normalized


def _as_utc(value: datetime) -> datetime:
    """SQLite returns naive timestamps while PostgreSQL preserves the timezone."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
