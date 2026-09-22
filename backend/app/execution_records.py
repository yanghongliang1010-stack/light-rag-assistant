# =============================================================================
# QA Core 模块说明：backend/app/execution_records.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""持久化受控问答执行版本凭证，不保存问答全文或业务明细。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Table,
    Uuid,
    insert,
)
from sqlalchemy.engine import Engine

from app.auth_bootstrap import metadata
from app.observability import current_correlation_id, log_event, normalize_correlation_id
from app.runtime_reliability import create_runtime_engine
from app.settings import load_dotenv

question_execution = Table(
    "question_execution",
    metadata,
    Column("execution_id", String(36), primary_key=True),
    Column("correlation_id", String(36), nullable=True),
    Column("route_decision", String(32), nullable=False),
    Column("outcome_code", String(64), nullable=False),
    Column("reason_code", String(64), nullable=True),
    Column(
        "data_version_id",
        Uuid(as_uuid=False),
        ForeignKey("data_version.data_version_id"),
        nullable=True,
    ),
    Column("knowledge_base_version_id", String(36), nullable=True),
    Column("metric_contract_version", String(64), nullable=True),
    Column("prompt_contract_version", String(64), nullable=True),
    Column("retrieval_contract_version", String(64), nullable=True),
    Column("model_runtime_ref", String(128), nullable=True),
    Column("model_runtime_mode", String(32), nullable=False),
    Column("answer_mode", String(64), nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True), nullable=False),
    Column("latency_ms", Integer(), nullable=False),
    CheckConstraint("latency_ms >= 0", name="ck_question_execution_latency_nonnegative"),
    CheckConstraint(
        "model_runtime_mode IN ('NO_MODEL_POLICY', 'LOCAL_MODEL_APPROVED', "
        "'EXTERNAL_MODEL_APPROVED', 'TEMPLATE_ONLY')",
        name="ck_question_execution_model_mode",
    ),
)


@dataclass(frozen=True)
class ExecutionVersionRecord:
    route_decision: str
    outcome_code: str
    reason_code: str | None
    data_version_id: str | None
    knowledge_base_version_id: str | None
    metric_contract_version: str | None
    prompt_contract_version: str | None
    retrieval_contract_version: str | None
    model_runtime_ref: str | None
    model_runtime_mode: str
    answer_mode: str
    started_at: datetime
    finished_at: datetime
    latency_ms: int
    correlation_id: str | None = None


class ExecutionRecordError(RuntimeError):
    """已启用的执行审计无法写入时，不能静默返回不可追溯的正式结果。"""


class SqlExecutionRecorder:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def record(self, record: ExecutionVersionRecord) -> str:
        try:
            execution_id = str(uuid4())
            correlation_id = normalize_correlation_id(
                record.correlation_id or current_correlation_id()
            )
            values = {**record.__dict__, "correlation_id": correlation_id}
            with self.engine.begin() as connection:
                connection.execute(
                    insert(question_execution).values(execution_id=execution_id, **values)
                )
        except Exception as error:
            raise ExecutionRecordError("EXECUTION_RECORDING_FAILED") from error
        log_event("query.execution_recorded", component="db", outcome="success")
        return execution_id


def recorder_from_environment() -> SqlExecutionRecorder | None:
    """仅在显式开启并提供本机数据库连接时写入正式执行记录。"""
    if os.getenv("QA_CORE_TESTING", "false").strip().lower() == "true":
        return None
    load_dotenv()
    if os.getenv("QA_CORE_EXECUTION_RECORDING_ENABLED", "false").strip().lower() != "true":
        return None
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError(
            "QA_CORE_EXECUTION_RECORDING_ENABLED=true 时必须配置 QA_CORE_DATABASE_URL。"
        )
    return SqlExecutionRecorder(create_runtime_engine(database_url))


def utc_now() -> datetime:
    return datetime.now(UTC)
