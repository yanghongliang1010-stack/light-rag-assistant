# =============================================================================
# QA Core 模块说明：backend/app/import_metrics.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""导入任务的低基数运行指标；只读取任务状态和时间聚合。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from app.import_models import IMPORT_STATES, import_task

TERMINAL_IMPORT_STATES = frozenset({"completed", "failed"})
ACTIVE_IMPORT_STATES = frozenset({"validating", "processing", "indexing"})


@dataclass(frozen=True)
class ImportMetricsSnapshot:
    """不含任务标识、文件、失败原文或业务数据的导入任务聚合快照。"""

    observed_at: datetime
    completed_task_count: int
    failed_task_count: int
    terminal_task_count: int
    success_rate: float
    failure_rate: float
    queue_depth: int
    active_task_count: int
    oldest_pending_seconds: int | None
    state_counts: dict[str, int]

    def as_response(self) -> dict[str, object]:
        return {
            "observed_at": self.observed_at,
            "completed_task_count": self.completed_task_count,
            "failed_task_count": self.failed_task_count,
            "terminal_task_count": self.terminal_task_count,
            "success_rate": self.success_rate,
            "failure_rate": self.failure_rate,
            "queue_depth": self.queue_depth,
            "active_task_count": self.active_task_count,
            "oldest_pending_seconds": self.oldest_pending_seconds,
            "state_counts": self.state_counts,
        }


class ImportMetricsService:
    """从任务事实表生成受控导入指标，不连接 Redis 或读取导入文件。"""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def snapshot(self, *, now: datetime | None = None) -> ImportMetricsSnapshot:
        observed_at = _utc_datetime(now or datetime.now(UTC))
        with self.engine.connect() as connection:
            rows = (
                connection.execute(
                    select(
                        import_task.c.state,
                        func.count().label("task_count"),
                        func.min(import_task.c.state_changed_at).label("oldest_state_entered_at"),
                    )
                    .where(import_task.c.task_type == "INGEST_AND_PUBLISH")
                    .group_by(import_task.c.state)
                )
                .mappings()
                .all()
            )

        state_counts = {state: 0 for state in IMPORT_STATES}
        oldest_pending_at: datetime | None = None
        for row in rows:
            state = str(row["state"])
            if state not in state_counts:
                raise ValueError("IMPORT_METRIC_STATE_NOT_ALLOWED")
            state_counts[state] = int(row["task_count"])
            if state == "pending":
                oldest_pending_at = row["oldest_state_entered_at"]

        completed = state_counts["completed"]
        failed = state_counts["failed"]
        terminal = completed + failed
        return ImportMetricsSnapshot(
            observed_at=observed_at,
            completed_task_count=completed,
            failed_task_count=failed,
            terminal_task_count=terminal,
            success_rate=_rate(completed, terminal),
            failure_rate=_rate(failed, terminal),
            queue_depth=state_counts["pending"],
            active_task_count=sum(state_counts[state] for state in ACTIVE_IMPORT_STATES),
            oldest_pending_seconds=(
                _elapsed_seconds(oldest_pending_at, observed_at)
                if oldest_pending_at is not None
                else None
            ),
            state_counts=state_counts,
        )


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


def _elapsed_seconds(started_at: datetime, observed_at: datetime) -> int:
    return max(0, int((observed_at - _utc_datetime(started_at)).total_seconds()))


def _utc_datetime(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
