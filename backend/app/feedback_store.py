# =============================================================================
# QA Core 模块说明：backend/app/feedback_store.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""P0 真实反馈闭环：仅持久化分类与安全运行引用。"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from threading import Lock
from typing import Protocol
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import make_url

from app.execution_records import question_execution
from app.import_models import agent_run, assistant_feedback
from app.runtime_reliability import create_runtime_engine
from app.settings import load_dotenv

FEEDBACK_CONTRACT_VERSION = "assistant-feedback-safe-v1"
_KINDS = frozenset({"helpful", "needs_improvement"})
_CATEGORIES = frozenset({"answer_quality", "routing", "evidence", "data_freshness", "ui", "other"})
_STATUSES = frozenset({"open", "in_review", "resolved", "dismissed"})
_SUBMISSION_FIELDS = frozenset(
    {
        "session_id",
        "feedback_kind",
        "category",
        "created_by_username",
        "agent_run_id",
        "execution_id",
    }
)


class FeedbackStoreError(ValueError):
    """输入、关联、状态或并发条件不满足时的稳定错误码。"""


@dataclass(frozen=True)
class FeedbackRecord:
    feedback_id: str
    session_id: str
    agent_run_id: str | None
    execution_id: str | None
    feedback_kind: str
    category: str
    status: str
    created_by_username: str
    assigned_to_username: str | None
    resolution_code: str | None
    row_version: int
    created_at: datetime
    updated_at: datetime


class FeedbackStore(Protocol):
    persistence: str

    def submit(
        self,
        *,
        session_id: str,
        feedback_kind: str,
        category: str,
        created_by_username: str,
        agent_run_id: str | None = None,
        execution_id: str | None = None,
    ) -> FeedbackRecord: ...

    def list(self, *, status: str | None = None, limit: int = 50) -> tuple[FeedbackRecord, ...]: ...

    def update_status(
        self,
        *,
        feedback_id: str,
        status: str,
        actor_username: str,
        expected_row_version: int,
        resolution_code: str | None = None,
    ) -> FeedbackRecord: ...


def _validate_submission(
    *,
    session_id: str,
    feedback_kind: str,
    category: str,
    created_by_username: str,
    agent_run_id: str | None = None,
    execution_id: str | None = None,
) -> None:
    if not session_id or len(session_id) > 80:
        raise FeedbackStoreError("FEEDBACK_SESSION_INVALID")
    if feedback_kind not in _KINDS:
        raise FeedbackStoreError("FEEDBACK_KIND_INVALID")
    if category not in _CATEGORIES:
        raise FeedbackStoreError("FEEDBACK_CATEGORY_INVALID")
    if not created_by_username or len(created_by_username) > 64:
        raise FeedbackStoreError("FEEDBACK_ACTOR_INVALID")
    if agent_run_id is not None and (not agent_run_id or len(agent_run_id) > 36):
        raise FeedbackStoreError("FEEDBACK_AGENT_RUN_INVALID")
    if execution_id is not None and (not execution_id or len(execution_id) > 36):
        raise FeedbackStoreError("FEEDBACK_EXECUTION_INVALID")


def _validate_submission_fields(values: dict) -> None:
    if set(values).difference(_SUBMISSION_FIELDS):
        raise FeedbackStoreError("FEEDBACK_FIELD_FORBIDDEN")


class InMemoryFeedbackStore:
    """公开合成 Mock 的真实 API 实现，进程退出后清空，绝不冒充 PostgreSQL。"""

    persistence = "mock_ephemeral"

    def __init__(self) -> None:
        self._records: dict[str, FeedbackRecord] = {}
        self._lock = Lock()

    def submit(self, **kwargs) -> FeedbackRecord:
        _validate_submission_fields(kwargs)
        _validate_submission(**kwargs)
        now = datetime.now(UTC)
        record = FeedbackRecord(
            feedback_id=str(uuid4()),
            session_id=kwargs["session_id"],
            agent_run_id=kwargs.get("agent_run_id"),
            execution_id=kwargs.get("execution_id"),
            feedback_kind=kwargs["feedback_kind"],
            category=kwargs["category"],
            status="open",
            created_by_username=kwargs["created_by_username"],
            assigned_to_username=None,
            resolution_code=None,
            row_version=1,
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self._records[record.feedback_id] = record
        return record

    def list(self, *, status: str | None = None, limit: int = 50) -> tuple[FeedbackRecord, ...]:
        _validate_list_arguments(status=status, limit=limit)
        with self._lock:
            records = tuple(self._records.values())
        selected = (item for item in records if status is None or item.status == status)
        return tuple(sorted(selected, key=lambda item: item.updated_at, reverse=True)[:limit])

    def update_status(self, **kwargs) -> FeedbackRecord:
        _validate_update(**kwargs)
        with self._lock:
            record = self._records.get(kwargs["feedback_id"])
            if record is None:
                raise FeedbackStoreError("FEEDBACK_NOT_FOUND")
            if record.row_version != kwargs["expected_row_version"]:
                raise FeedbackStoreError("FEEDBACK_OPTIMISTIC_CONFLICT")
            updated = replace(
                record,
                status=kwargs["status"],
                assigned_to_username=kwargs["actor_username"],
                resolution_code=kwargs.get("resolution_code"),
                row_version=record.row_version + 1,
                updated_at=datetime.now(UTC),
            )
            self._records[updated.feedback_id] = updated
        return updated


class SqlFeedbackStore:
    persistence = "postgresql_persisted"

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def submit(self, **kwargs) -> FeedbackRecord:
        _validate_submission_fields(kwargs)
        _validate_submission(**kwargs)
        now = datetime.now(UTC)
        feedback_id = str(uuid4())
        with self.engine.begin() as connection:
            self._assert_reference(
                connection,
                agent_run_id=kwargs.get("agent_run_id"),
                execution_id=kwargs.get("execution_id"),
            )
            connection.execute(
                assistant_feedback.insert().values(
                    feedback_id=feedback_id,
                    session_id=kwargs["session_id"],
                    agent_run_id=kwargs.get("agent_run_id"),
                    execution_id=kwargs.get("execution_id"),
                    feedback_kind=kwargs["feedback_kind"],
                    category=kwargs["category"],
                    status="open",
                    created_by_username=kwargs["created_by_username"],
                    assigned_to_username=None,
                    resolution_code=None,
                    row_version=1,
                    created_at=now,
                    updated_at=now,
                )
            )
        return self.get(feedback_id)

    def get(self, feedback_id: str) -> FeedbackRecord:
        with self.engine.connect() as connection:
            row = (
                connection.execute(
                    select(assistant_feedback).where(
                        assistant_feedback.c.feedback_id == feedback_id
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            raise FeedbackStoreError("FEEDBACK_NOT_FOUND")
        return _from_row(row)

    def list(self, *, status: str | None = None, limit: int = 50) -> tuple[FeedbackRecord, ...]:
        _validate_list_arguments(status=status, limit=limit)
        statement = (
            select(assistant_feedback).order_by(assistant_feedback.c.updated_at.desc()).limit(limit)
        )
        if status is not None:
            statement = statement.where(assistant_feedback.c.status == status)
        with self.engine.connect() as connection:
            rows = connection.execute(statement).mappings().all()
        return tuple(_from_row(row) for row in rows)

    def update_status(self, **kwargs) -> FeedbackRecord:
        _validate_update(**kwargs)
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            row = (
                connection.execute(
                    select(assistant_feedback).where(
                        assistant_feedback.c.feedback_id == kwargs["feedback_id"]
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                raise FeedbackStoreError("FEEDBACK_NOT_FOUND")
            if int(row["row_version"]) != kwargs["expected_row_version"]:
                raise FeedbackStoreError("FEEDBACK_OPTIMISTIC_CONFLICT")
            updated = connection.execute(
                assistant_feedback.update()
                .where(
                    assistant_feedback.c.feedback_id == kwargs["feedback_id"],
                    assistant_feedback.c.row_version == kwargs["expected_row_version"],
                )
                .values(
                    status=kwargs["status"],
                    assigned_to_username=kwargs["actor_username"],
                    resolution_code=kwargs.get("resolution_code"),
                    row_version=kwargs["expected_row_version"] + 1,
                    updated_at=now,
                )
            )
            if updated.rowcount != 1:
                raise FeedbackStoreError("FEEDBACK_OPTIMISTIC_CONFLICT")
        return self.get(kwargs["feedback_id"])

    @staticmethod
    def _assert_reference(
        connection, *, agent_run_id: str | None, execution_id: str | None
    ) -> None:
        if agent_run_id is not None:
            exists = connection.execute(
                select(agent_run.c.run_id).where(agent_run.c.run_id == agent_run_id)
            ).scalar_one_or_none()
            if exists is None:
                raise FeedbackStoreError("FEEDBACK_AGENT_RUN_NOT_FOUND")
        if execution_id is not None:
            exists = connection.execute(
                select(question_execution.c.execution_id).where(
                    question_execution.c.execution_id == execution_id
                )
            ).scalar_one_or_none()
            if exists is None:
                raise FeedbackStoreError("FEEDBACK_EXECUTION_NOT_FOUND")


def _validate_list_arguments(*, status: str | None, limit: int) -> None:
    if status is not None and status not in _STATUSES:
        raise FeedbackStoreError("FEEDBACK_STATUS_INVALID")
    if not 1 <= limit <= 100:
        raise FeedbackStoreError("FEEDBACK_LIMIT_INVALID")


def _validate_update(
    *,
    feedback_id: str,
    status: str,
    actor_username: str,
    expected_row_version: int,
    resolution_code: str | None = None,
) -> None:
    if not feedback_id or len(feedback_id) > 36:
        raise FeedbackStoreError("FEEDBACK_NOT_FOUND")
    if status not in _STATUSES:
        raise FeedbackStoreError("FEEDBACK_STATUS_INVALID")
    if not actor_username or len(actor_username) > 64:
        raise FeedbackStoreError("FEEDBACK_ACTOR_INVALID")
    if not isinstance(expected_row_version, int) or expected_row_version < 1:
        raise FeedbackStoreError("FEEDBACK_OPTIMISTIC_CONFLICT")
    if resolution_code is not None and (
        not resolution_code or len(resolution_code) > 64 or "\n" in resolution_code
    ):
        raise FeedbackStoreError("FEEDBACK_RESOLUTION_INVALID")


def _from_row(row) -> FeedbackRecord:
    return FeedbackRecord(
        feedback_id=str(row["feedback_id"]),
        session_id=str(row["session_id"]),
        agent_run_id=str(row["agent_run_id"]) if row["agent_run_id"] else None,
        execution_id=str(row["execution_id"]) if row["execution_id"] else None,
        feedback_kind=str(row["feedback_kind"]),
        category=str(row["category"]),
        status=str(row["status"]),
        created_by_username=str(row["created_by_username"]),
        assigned_to_username=(
            str(row["assigned_to_username"]) if row["assigned_to_username"] else None
        ),
        resolution_code=str(row["resolution_code"]) if row["resolution_code"] else None,
        row_version=int(row["row_version"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def store_from_environment() -> FeedbackStore:
    """未配置数据库时保持可演示的进程内 Mock；持久化只接受 PostgreSQL。

    SQLite 是公开合成测试的夹具，不得因某个错误的运行时 URL 被页面标成
    ``postgresql_persisted``。测试可以直接构造 :class:`SqlFeedbackStore` 使用
    SQLite 验证 SQL 合同；实际环境的工厂只允许 PostgreSQL。
    """
    load_dotenv()
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    if not database_url:
        return InMemoryFeedbackStore()
    if not make_url(database_url).drivername.startswith("postgresql"):
        raise RuntimeError(
            "QA_CORE_DATABASE_URL 必须是 PostgreSQL，反馈持久化拒绝使用非生产数据库。"
        )
    return SqlFeedbackStore(create_runtime_engine(database_url))
