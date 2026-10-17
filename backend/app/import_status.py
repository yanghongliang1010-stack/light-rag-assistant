# =============================================================================
# QA Core 模块说明：backend/app/import_status.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""导入任务的受控只读状态查询。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.engine import Engine

from app.import_models import (
    import_failure_report,
    import_file,
    import_task,
    import_task_checkpoint,
)
from app.ingestion_checkpoints import (
    CANDIDATE_VERSION_ALLOCATED,
    INDEX_REQUIREMENT_DECIDED,
    INDEX_VERIFIED_OR_NA,
    INPUTS_VERIFIED,
    MANIFEST_LOCKED,
    ORDER_FACTS_STAGED,
    PRODUCT_SNAPSHOT_STAGED,
    RECONCILIATION_PASSED,
    SCHEMA_AND_KEYS_VALIDATED,
)

_CHECKPOINTS = (
    MANIFEST_LOCKED,
    INPUTS_VERIFIED,
    SCHEMA_AND_KEYS_VALIDATED,
    CANDIDATE_VERSION_ALLOCATED,
    PRODUCT_SNAPSHOT_STAGED,
    ORDER_FACTS_STAGED,
    RECONCILIATION_PASSED,
    INDEX_REQUIREMENT_DECIDED,
    INDEX_VERIFIED_OR_NA,
)
_STEP_LABELS = {
    "MANIFEST_LOCKED": "导入清单已确认",
    "INPUTS_VERIFIED": "导入文件已核验",
    "SCHEMA_AND_KEYS_VALIDATED": "字段与主键已校验",
    "CANDIDATE_VERSION_ALLOCATED": "候选数据版本已创建",
    "PRODUCT_SNAPSHOT_STAGED": "商品快照已暂存",
    "ORDER_FACTS_STAGED": "订单明细已暂存",
    "RECONCILIATION_PASSED": "数据核对已通过",
    "INDEX_REQUIREMENT_DECIDED": "索引要求已确认",
    "INDEX_VERIFIED_OR_NA": "索引已验证或无需建立",
}
_STATE_LABELS = {
    "pending": "等待处理",
    "validating": "校验导入文件",
    "processing": "暂存业务数据",
    "indexing": "验证索引与发布条件",
    "completed": "已完成",
    "failed": "处理失败",
}


@dataclass(frozen=True)
class CompletedImportStep:
    key: str
    label: str
    completed_at: datetime


@dataclass(frozen=True)
class ImportTaskStatus:
    task_id: str
    batch_id: str
    state: str
    state_label: str
    attempt_no: int
    created_at: datetime
    state_changed_at: datetime
    finished_at: datetime | None
    completed_step_count: int
    total_step_count: int
    latest_completed_step: CompletedImportStep | None
    completed_steps: tuple[CompletedImportStep, ...]
    failed_step: str | None
    failure_message: str | None
    recommended_action: str | None
    can_retry: bool
    can_cancel: bool
    target_module: str | None = None


class ImportStatusService:
    """按创建人隔离任务状态，只返回受控的进度和失败摘要。"""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def list_for_user(
        self,
        user_id: str,
        *,
        limit: int = 20,
        offset: int = 0,
        state_filter: str = "",
        query: str = "",
    ) -> list[ImportTaskStatus]:
        if not 1 <= limit <= 50:
            raise ValueError("IMPORT_STATUS_LIMIT_REJECTED")
        if type(offset) is not int or not 0 <= offset <= 100_000 or len(query) > 128:
            raise ValueError("IMPORT_STATUS_LIMIT_REJECTED")
        statement = select(import_task).where(import_task.c.created_by_user_id == user_id)
        if state_filter == "active":
            statement = statement.where(
                import_task.c.state.in_(["pending", "validating", "processing", "indexing"])
            )
        elif state_filter == "cancelled":
            statement = statement.where(import_task.c.failure_code == "CANCELLED_BY_OWNER")
        elif state_filter == "failed":
            statement = statement.where(
                import_task.c.state == "failed",
                or_(
                    import_task.c.failure_code.is_(None),
                    import_task.c.failure_code != "CANCELLED_BY_OWNER",
                ),
            )
        elif state_filter == "completed":
            statement = statement.where(import_task.c.state == "completed")
        elif state_filter not in {"", "all"}:
            raise ValueError("IMPORT_STATUS_FILTER_REJECTED")
        if query:
            statement = statement.where(
                or_(
                    import_task.c.task_id.contains(query, autoescape=True),
                    import_task.c.batch_id.contains(query, autoescape=True),
                )
            )
        with self.engine.connect() as connection:
            tasks = (
                connection.execute(
                    statement.order_by(
                        import_task.c.created_at.desc(),
                        import_task.c.attempt_no.desc(),
                        import_task.c.task_id.desc(),
                    )
                    .limit(limit)
                    .offset(offset)
                )
                .mappings()
                .all()
            )
            return [self._status_for_task(connection, task) for task in tasks]

    def _status_for_task(self, connection, task) -> ImportTaskStatus:
        task_id = str(task["task_id"])
        kinds = set(
            connection.execute(
                select(import_file.c.entity_kind).where(import_file.c.batch_id == task["batch_id"])
            ).scalars()
        )
        checkpoints = (
            connection.execute(
                select(
                    import_task_checkpoint.c.checkpoint_key,
                    import_task_checkpoint.c.sequence_no,
                    import_task_checkpoint.c.completed_at,
                )
                .where(import_task_checkpoint.c.task_id == task_id)
                .order_by(import_task_checkpoint.c.sequence_no)
            )
            .mappings()
            .all()
        )
        completed_steps = tuple(
            CompletedImportStep(
                str(row["checkpoint_key"]),
                _STEP_LABELS[str(row["checkpoint_key"])],
                row["completed_at"],
            )
            for row in checkpoints
            if str(row["checkpoint_key"]) in _STEP_LABELS
        )
        report = (
            connection.execute(
                select(
                    import_failure_report.c.user_message, import_failure_report.c.recommended_action
                ).where(import_failure_report.c.task_id == task_id)
            )
            .mappings()
            .one_or_none()
        )
        state = str(task["state"])
        failed_from_state = task["failed_from_state"]
        cancelled = str(task["failure_code"] or "") == "CANCELLED_BY_OWNER"
        return ImportTaskStatus(
            task_id=task_id,
            batch_id=str(task["batch_id"]),
            state=state,
            state_label="已取消" if cancelled else _STATE_LABELS.get(state, "状态未知"),
            attempt_no=int(task["attempt_no"]),
            created_at=task["created_at"],
            state_changed_at=task["state_changed_at"],
            finished_at=task["finished_at"],
            completed_step_count=len(completed_steps),
            total_step_count=len(_CHECKPOINTS) - (1 if kinds == {"PRODUCT_MASTER"} else 0),
            latest_completed_step=completed_steps[-1] if completed_steps else None,
            completed_steps=completed_steps,
            failed_step=(
                _STATE_LABELS.get(str(failed_from_state), "处理过程")
                if failed_from_state is not None
                else None
            ),
            failure_message=str(report["user_message"]) if report is not None else None,
            recommended_action=str(report["recommended_action"]) if report is not None else None,
            can_retry=(state == "failed" and not cancelled and int(task["attempt_no"]) < 3),
            can_cancel=state == "pending",
            target_module="catalog" if "PRODUCT_MASTER" in kinds else None,
        )
