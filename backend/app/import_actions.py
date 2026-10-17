# =============================================================================
# QA Core 模块说明：backend/app/import_actions.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""导入任务的受控人工取消与失败重试，不读取或返回私有文件内容。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app.import_admission import ImportAdmissionService, TaskDispatcher
from app.import_models import (
    import_failure_report,
    import_file,
    import_task,
    import_task_checkpoint,
)
from app.ingestion_checkpoints import (
    CHECKPOINT_HANDLER_VERSION,
    MANIFEST_LOCKED,
    checkpoint_summary,
)
from app.ingestion_worker import MAX_IMPORT_ATTEMPTS


class ImportTaskActionError(ValueError):
    """动作失败使用稳定、无内容的原因码。"""


@dataclass(frozen=True)
class ImportTaskActionResult:
    task_id: str
    state: str
    dispatch_state: str


class ImportTaskActionService:
    def __init__(self, engine: Engine, dispatcher: TaskDispatcher) -> None:
        self.engine = engine
        self.dispatcher = dispatcher

    def cancel_pending(
        self, *, task_id: str, user_id: str, now: datetime | None = None
    ) -> ImportTaskActionResult:
        current_time = now or datetime.now(UTC)
        with self.engine.begin() as connection:
            task = self._owned_task(connection, task_id, user_id)
            if task["state"] != "pending":
                raise ImportTaskActionError("IMPORT_CANCEL_NOT_AVAILABLE")
            changed = connection.execute(
                update(import_task)
                .where(import_task.c.task_id == task_id, import_task.c.state == "pending")
                .values(
                    state="failed",
                    state_changed_at=current_time,
                    finished_at=current_time,
                    failed_from_state="pending",
                    failure_code="CANCELLED_BY_OWNER",
                )
            )
            if changed.rowcount != 1:
                raise ImportTaskActionError("IMPORT_TASK_STATE_CHANGED")
            connection.execute(
                import_failure_report.insert().values(
                    failure_report_id=str(uuid4()),
                    task_id=task_id,
                    failure_code="CANCELLED_BY_OWNER",
                    error_category="import_contract",
                    user_message="该导入在开始处理前已取消，未发布任何候选数据版本。",
                    recommended_action="核对文件和导入信息后，可重新预检并提交新的批次。",
                    created_at=current_time,
                )
            )
        return ImportTaskActionResult(task_id=task_id, state="failed", dispatch_state="cancelled")

    def retry_failed(
        self, *, task_id: str, user_id: str, now: datetime | None = None
    ) -> ImportTaskActionResult:
        current_time = now or datetime.now(UTC)
        try:
            with self.engine.begin() as connection:
                failed = self._owned_task(connection, task_id, user_id)
                if failed["state"] != "failed" or failed["failure_code"] == "CANCELLED_BY_OWNER":
                    raise ImportTaskActionError("IMPORT_RETRY_NOT_AVAILABLE")
                if int(failed["attempt_no"]) >= MAX_IMPORT_ATTEMPTS:
                    raise ImportTaskActionError("IMPORT_RETRY_LIMIT_REACHED")
                active = connection.execute(
                    select(import_task.c.task_id).where(
                        import_task.c.batch_id == failed["batch_id"],
                        import_task.c.state.in_(
                            ("pending", "validating", "processing", "indexing")
                        ),
                    )
                ).scalar_one_or_none()
                if active is not None:
                    raise ImportTaskActionError("IMPORT_RETRY_ALREADY_ACTIVE")
                file_count, total_byte_count = connection.execute(
                    select(
                        func.count(import_file.c.import_file_id),
                        func.coalesce(func.sum(import_file.c.byte_size), 0),
                    ).where(import_file.c.batch_id == failed["batch_id"])
                ).one()
                retry_task_id = str(uuid4())
                connection.execute(
                    import_task.insert().values(
                        task_id=retry_task_id,
                        correlation_id=failed["correlation_id"],
                        batch_id=failed["batch_id"],
                        attempt_no=int(failed["attempt_no"]) + 1,
                        recovered_from_task_id=task_id,
                        manifest_fingerprint=failed["manifest_fingerprint"],
                        task_type=failed["task_type"],
                        state="pending",
                        created_at=current_time,
                        state_changed_at=current_time,
                        claimed_at=None,
                        claim_token=None,
                        claim_expires_at=None,
                        dispatch_state="pending",
                        dispatch_attempts=0,
                        last_dispatch_at=None,
                        dispatched_at=None,
                        finished_at=None,
                        failed_from_state=None,
                        failure_code=None,
                        created_by_user_id=user_id,
                    )
                )
                connection.execute(
                    import_task_checkpoint.insert().values(
                        checkpoint_id=str(uuid4()),
                        task_id=retry_task_id,
                        checkpoint_key=MANIFEST_LOCKED[1],
                        sequence_no=MANIFEST_LOCKED[0],
                        input_fingerprint=failed["manifest_fingerprint"],
                        handler_version=CHECKPOINT_HANDLER_VERSION,
                        summary_json=checkpoint_summary(
                            file_count=int(file_count), total_byte_count=int(total_byte_count)
                        ),
                        completed_at=current_time,
                    )
                )
        except IntegrityError as error:
            raise ImportTaskActionError("IMPORT_RETRY_ALREADY_ACTIVE") from error
        dispatch_state = ImportAdmissionService(self.engine, self.dispatcher).dispatch_pending_task(
            retry_task_id, now=current_time
        )
        return ImportTaskActionResult(
            task_id=retry_task_id, state="pending", dispatch_state=dispatch_state
        )

    @staticmethod
    def _owned_task(connection, task_id: str, user_id: str):
        task = (
            connection.execute(
                select(import_task).where(
                    import_task.c.task_id == task_id, import_task.c.created_by_user_id == user_id
                )
            )
            .mappings()
            .one_or_none()
        )
        if task is None:
            raise ImportTaskActionError("IMPORT_TASK_NOT_FOUND")
        return task
