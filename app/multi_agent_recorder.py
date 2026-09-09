"""多 Agent 运行记录与步骤轨迹：只保存白名单元数据，不含正文与密钥。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.engine import Engine

from app import import_models  # noqa: F401
from app.import_models import agent_run, agent_run_step
from app.multi_agent_engine import ExecutionOutcome
from app.observability import current_correlation_id
from app.runtime_reliability import create_runtime_engine
from app.settings import load_dotenv

RUN_RECORDING_CONTRACT = "multi-agent-run-records-v1"
_RUN_STATE_SUCCESS = "completed"
_RUN_STATE_FAILED = "failed"


class MultiAgentRecordingError(RuntimeError):
    """运行记录写入失败时不会伪装成功执行。"""


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    workflow_key: str
    workflow_version: str
    route_intent: str
    execution_mode: str
    answer_mode: str
    reason_code: str | None
    run_state: str
    total_elapsed_ms: int
    model_called: bool
    created_at: datetime
    steps: tuple[dict, ...] = ()


class SqlMultiAgentRunRecorder:
    """把执行轨迹的安全摘要写入 agent_run/agent_run_step。"""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def save(self, outcome: ExecutionOutcome) -> str:
        trace = outcome.trace
        run_id = str(uuid4())
        run_state = (
            _RUN_STATE_FAILED if outcome.result.degraded_reason is not None else _RUN_STATE_SUCCESS
        )
        now = datetime.now(UTC)
        try:
            with self.engine.begin() as connection:
                connection.execute(
                    agent_run.insert().values(
                        run_id=run_id,
                        correlation_id=current_correlation_id() or "",
                        workflow_key=trace.workflow_key,
                        workflow_version=trace.workflow_version,
                        route_intent=trace.route_intent.value,
                        execution_mode=trace.execution_mode,
                        answer_mode=trace.answer_mode,
                        reason_code=trace.reason_code,
                        run_state=run_state,
                        total_elapsed_ms=trace.total_elapsed_ms,
                        model_called=False,
                        prompt_tokens=None,
                        completion_tokens=None,
                        runtime_ref=trace.runtime_ref,
                        created_at=now,
                    )
                )
                for position, step in enumerate(trace.steps, start=1):
                    connection.execute(
                        agent_run_step.insert().values(
                            step_run_id=str(uuid4()),
                            run_id=run_id,
                            step_key=step.step_key,
                            agent_key=step.agent_key,
                            step_state=step.status,
                            elapsed_ms=step.elapsed_ms,
                            reason_code=step.reason_code,
                            position_no=position,
                        )
                    )
        except Exception as error:
            raise MultiAgentRecordingError("AGENT_RUN_RECORDING_FAILED") from error
        return run_id

    def list_runs(self, *, limit: int = 20) -> tuple[RunRecord, ...]:
        with self.engine.connect() as connection:
            rows = (
                connection.execute(
                    select(agent_run).order_by(agent_run.c.created_at.desc()).limit(limit)
                )
                .mappings()
                .all()
            )
        return tuple(
            RunRecord(
                run_id=str(row["run_id"]),
                workflow_key=str(row["workflow_key"]),
                workflow_version=str(row["workflow_version"]),
                route_intent=str(row["route_intent"]),
                execution_mode=str(row["execution_mode"]),
                answer_mode=str(row["answer_mode"]),
                reason_code=row["reason_code"],
                run_state=str(row["run_state"]),
                total_elapsed_ms=int(row["total_elapsed_ms"]),
                model_called=bool(row["model_called"]),
                created_at=row["created_at"],
            )
            for row in rows
        )

    def load_run(self, run_id: str) -> RunRecord | None:
        with self.engine.connect() as connection:
            row = (
                connection.execute(select(agent_run).where(agent_run.c.run_id == run_id))
                .mappings()
                .first()
            )
            if row is None:
                return None
            steps = (
                connection.execute(
                    select(agent_run_step)
                    .where(agent_run_step.c.run_id == run_id)
                    .order_by(agent_run_step.c.position_no)
                )
                .mappings()
                .all()
            )
        return RunRecord(
            run_id=str(row["run_id"]),
            workflow_key=str(row["workflow_key"]),
            workflow_version=str(row["workflow_version"]),
            route_intent=str(row["route_intent"]),
            execution_mode=str(row["execution_mode"]),
            answer_mode=str(row["answer_mode"]),
            reason_code=row["reason_code"],
            run_state=str(row["run_state"]),
            total_elapsed_ms=int(row["total_elapsed_ms"]),
            model_called=bool(row["model_called"]),
            created_at=row["created_at"],
            steps=tuple(
                {
                    "step_key": str(step["step_key"]),
                    "agent_key": str(step["agent_key"]),
                    "step_state": str(step["step_state"]),
                    "elapsed_ms": int(step["elapsed_ms"]),
                    "reason_code": step["reason_code"],
                }
                for step in steps
            ),
        )


def recorder_from_environment() -> SqlMultiAgentRunRecorder | None:
    """多 Agent 记录仅在显式开启且数据库可用时启用。"""
    load_dotenv()
    if os.getenv("QA_CORE_MULTI_AGENT_RECORDING_ENABLED", "false").strip().lower() != "true":
        return None
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    if not database_url:
        return None
    return SqlMultiAgentRunRecorder(create_runtime_engine(database_url))
