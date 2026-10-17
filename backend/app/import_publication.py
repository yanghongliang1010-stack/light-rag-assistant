# =============================================================================
# QA Core 模块说明：backend/app/import_publication.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""导入成功后的原子版本发布与提交后缓存清理。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.engine import Engine

from app.catalog_csv import CatalogError
from app.catalog_service import publish_catalog
from app.import_models import data_version, import_file, import_task, import_task_checkpoint
from app.query_response_cache import invalidate_cache_namespace

_COMMON_REQUIRED_PUBLICATION_CHECKPOINTS = {
    "MANIFEST_LOCKED",
    "INPUTS_VERIFIED",
    "SCHEMA_AND_KEYS_VALIDATED",
    "CANDIDATE_VERSION_ALLOCATED",
    "RECONCILIATION_PASSED",
    "INDEX_REQUIREMENT_DECIDED",
    "INDEX_VERIFIED_OR_NA",
}
_RETAIL_REQUIRED_PUBLICATION_CHECKPOINTS = {
    *_COMMON_REQUIRED_PUBLICATION_CHECKPOINTS,
    "PRODUCT_SNAPSHOT_STAGED",
    "ORDER_FACTS_STAGED",
}
# 阶段 14：单实体域批次的落地检查点（每任务只含一种域实体）。
_DOMAIN_FACTS_STAGED_CHECKPOINTS = {
    "EXPENSE_DETAIL": "EXPENSE_FACTS_STAGED",
    "LEAD_DETAIL": "LEAD_FACTS_STAGED",
    "REFUND_DETAIL": "REFUND_FACTS_STAGED",
    "INVENTORY_SNAPSHOT": "INVENTORY_FACTS_STAGED",
}
_NO_AUTHORIZED_DOCUMENTS = "not_applicable_no_authorized_documents"


class PublicationError(RuntimeError):
    """发布条件不满足时使用的受控错误码。"""


class PublishedVersionCacheCleaner(Protocol):
    """只清理已发布版本的缓存登记；不得读取或决定发布事实。"""

    def clear_after_data_publication(
        self,
        *,
        source_system: str,
        retired_data_version_id: str | None,
        published_data_version_id: str,
    ) -> None: ...


class NoopPublishedVersionCacheCleaner:
    """当前未启用 Redis 时的受控空实现；逻辑失效仍由版本化 Key 保证。"""

    def clear_after_data_publication(
        self,
        *,
        source_system: str,
        retired_data_version_id: str | None,
        published_data_version_id: str,
    ) -> None:
        del source_system, retired_data_version_id, published_data_version_id


class ResponseCacheCleaner:
    """只在发布事务提交后失效本机／Redis 回答缓存。"""

    def clear_after_data_publication(self, **_):
        invalidate_cache_namespace("query-response")


@dataclass(frozen=True)
class PublicationResult:
    task_id: str
    data_version_id: str
    retired_data_version_id: str | None
    knowledge_base_action: str
    cache_cleanup_state: str
    already_published: bool = False


class ImportPublicationService:
    """将完成索引的候选数据版本作为唯一正式版本发布。"""

    def __init__(
        self,
        engine: Engine,
        cache_cleaner: PublishedVersionCacheCleaner | None = None,
    ) -> None:
        self.engine = engine
        self.cache_cleaner = cache_cleaner or ResponseCacheCleaner()

    def publish(
        self,
        task_id: str,
        *,
        now: datetime | None = None,
        claim_token: str | None = None,
    ) -> PublicationResult:
        task_id = str(UUID(task_id))
        current_time = now or datetime.now(UTC)
        record = self._publish_in_transaction(task_id, current_time, claim_token)
        if record.already_published:
            return PublicationResult(
                task_id=record.task_id,
                data_version_id=record.data_version_id,
                retired_data_version_id=None,
                knowledge_base_action=record.knowledge_base_action,
                cache_cleanup_state="not_required_already_published",
                already_published=True,
            )
        try:
            self.cache_cleaner.clear_after_data_publication(
                source_system=record.source_system,
                retired_data_version_id=record.retired_data_version_id,
                published_data_version_id=record.data_version_id,
            )
        except Exception:
            return PublicationResult(
                task_id=record.task_id,
                data_version_id=record.data_version_id,
                retired_data_version_id=record.retired_data_version_id,
                knowledge_base_action=record.knowledge_base_action,
                cache_cleanup_state="best_effort_failed",
            )
        return PublicationResult(
            task_id=record.task_id,
            data_version_id=record.data_version_id,
            retired_data_version_id=record.retired_data_version_id,
            knowledge_base_action=record.knowledge_base_action,
            cache_cleanup_state="completed",
        )

    def _publish_in_transaction(
        self, task_id: str, current_time: datetime, claim_token: str | None
    ) -> "_PublicationRecord":
        with self.engine.begin() as connection:
            task = (
                connection.execute(select(import_task).where(import_task.c.task_id == task_id))
                .mappings()
                .one_or_none()
            )
            if task is None:
                raise PublicationError("TASK_NOT_FOUND")
            batch_id = str(task["batch_id"])
            if task["state"] == "completed":
                published = self._published_version_for_batch(connection, batch_id)
                if published is None:
                    raise PublicationError("COMPLETED_TASK_WITHOUT_PUBLISHED_VERSION")
                return _PublicationRecord(
                    task_id=task_id,
                    data_version_id=str(published["data_version_id"]),
                    retired_data_version_id=None,
                    source_system=str(published["source_system"]),
                    knowledge_base_action=_NO_AUTHORIZED_DOCUMENTS,
                    already_published=True,
                )
            if task["state"] != "indexing":
                raise PublicationError("TASK_NOT_READY_TO_PUBLISH")
            if claim_token is not None and task["claim_token"] != claim_token:
                raise PublicationError("TASK_CLAIM_LOST")
            self._require_publication_checkpoints(connection, task_id)
            candidate = (
                connection.execute(
                    select(data_version).where(
                        data_version.c.origin_batch_id == batch_id,
                        data_version.c.visibility_state == "candidate",
                    )
                )
                .mappings()
                .one_or_none()
            )
            if candidate is None:
                raise PublicationError("CANDIDATE_DATA_VERSION_MISSING")
            self._require_no_authorized_documents(connection, task_id)
            source_system = str(candidate["source_system"])
            try:
                publish_catalog(connection, candidate, current_time)
            except CatalogError as error:
                raise PublicationError("CATALOG_CONFLICT_REQUIRES_PREVIEW") from error
            prior_current = (
                connection.execute(
                    select(data_version).where(
                        data_version.c.source_system == source_system,
                        data_version.c.visibility_state == "published",
                        data_version.c.retired_at.is_(None),
                    )
                )
                .mappings()
                .all()
            )
            if len(prior_current) > 1:
                raise PublicationError("CURRENT_PUBLISHED_DATA_VERSION_NOT_UNIQUE")
            retired_data_version_id = (
                str(prior_current[0]["data_version_id"]) if prior_current else None
            )
            if retired_data_version_id is not None:
                connection.execute(
                    update(data_version)
                    .where(data_version.c.data_version_id == retired_data_version_id)
                    .values(retired_at=current_time)
                )
            candidate_id = str(candidate["data_version_id"])
            connection.execute(
                update(data_version)
                .where(
                    data_version.c.data_version_id == candidate_id,
                    data_version.c.visibility_state == "candidate",
                )
                .values(
                    version_key=f"data-{candidate_id}",
                    visibility_state="published",
                    published_at=current_time,
                )
            )
            task_conditions = [
                import_task.c.task_id == task_id,
                import_task.c.state == "indexing",
            ]
            if claim_token is not None:
                task_conditions.append(import_task.c.claim_token == claim_token)
            transitioned = connection.execute(
                update(import_task)
                .where(*task_conditions)
                .values(
                    state="completed",
                    state_changed_at=current_time,
                    finished_at=current_time,
                    claim_token=None,
                    claim_expires_at=None,
                )
            )
            if transitioned.rowcount != 1:
                raise PublicationError("TASK_STATE_CHANGED_DURING_PUBLICATION")
            return _PublicationRecord(
                task_id=task_id,
                data_version_id=candidate_id,
                retired_data_version_id=retired_data_version_id,
                source_system=source_system,
                knowledge_base_action=_NO_AUTHORIZED_DOCUMENTS,
                already_published=False,
            )

    @staticmethod
    def _published_version_for_batch(connection, batch_id: str) -> dict[str, object] | None:
        version = (
            connection.execute(
                select(data_version).where(
                    data_version.c.origin_batch_id == batch_id,
                    data_version.c.visibility_state == "published",
                    data_version.c.published_at.is_not(None),
                    data_version.c.retired_at.is_(None),
                )
            )
            .mappings()
            .one_or_none()
        )
        return dict(version) if version is not None else None

    @staticmethod
    def _require_publication_checkpoints(connection, task_id: str) -> None:
        checkpoint_keys = set(
            connection.execute(
                select(import_task_checkpoint.c.checkpoint_key).where(
                    import_task_checkpoint.c.task_id == task_id
                )
            ).scalars()
        )
        batch_id = connection.execute(
            select(import_task.c.batch_id).where(import_task.c.task_id == task_id)
        ).scalar_one()
        kinds = set(
            connection.execute(
                select(import_file.c.entity_kind).where(import_file.c.batch_id == batch_id)
            ).scalars()
        )
        if kinds == {"PRODUCT_MASTER", "ORDER_DETAIL"}:
            required = _RETAIL_REQUIRED_PUBLICATION_CHECKPOINTS
        elif kinds == {"PRODUCT_MASTER"}:
            required = _COMMON_REQUIRED_PUBLICATION_CHECKPOINTS | {"PRODUCT_SNAPSHOT_STAGED"}
        elif kinds and kinds <= set(_DOMAIN_FACTS_STAGED_CHECKPOINTS):
            required = _COMMON_REQUIRED_PUBLICATION_CHECKPOINTS | {
                _DOMAIN_FACTS_STAGED_CHECKPOINTS[kind] for kind in kinds
            }
        else:
            raise PublicationError("PUBLISH_CHECKPOINTS_INCOMPLETE")
        if not required <= checkpoint_keys:
            raise PublicationError("PUBLISH_CHECKPOINTS_INCOMPLETE")

    @staticmethod
    def _require_no_authorized_documents(connection, task_id: str) -> None:
        index_result = connection.execute(
            select(import_task_checkpoint.c.summary_json).where(
                import_task_checkpoint.c.task_id == task_id,
                import_task_checkpoint.c.checkpoint_key == "INDEX_VERIFIED_OR_NA",
            )
        ).scalar_one_or_none()
        if (
            not isinstance(index_result, dict)
            or index_result.get("index_result") != _NO_AUTHORIZED_DOCUMENTS
        ):
            raise PublicationError("KNOWLEDGE_BASE_PUBLICATION_NOT_IMPLEMENTED")


@dataclass(frozen=True)
class _PublicationRecord:
    task_id: str
    data_version_id: str
    retired_data_version_id: str | None
    source_system: str
    knowledge_base_action: str
    already_published: bool
