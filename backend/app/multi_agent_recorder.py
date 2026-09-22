# =============================================================================
# QA Core 模块说明：backend/app/multi_agent_recorder.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""多 Agent 运行记录与步骤轨迹：只保存白名单元数据，不含正文与密钥。"""

from __future__ import annotations

import os
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Lock
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import make_url

from app import import_models  # noqa: F401
from app.import_models import agent_run, agent_run_step
from app.multi_agent_control_plane import LocalMultiAgentControlPlane, build_default_control_plane
from app.multi_agent_engine import ExecutionOutcome
from app.observability import current_correlation_id
from app.operational_observability import record_agent_run_metrics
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
    parent_run_id: str | None = None
    idempotency_ref: str | None = None
    release_ref: str | None = None
    execution_agent_key: str | None = None
    policy_ref: str | None = None
    skill_revisions: tuple[str, ...] = ()
    tool_elapsed_ms: int = 0
    retry_count: int = 0
    model_latency_ms: int | None = None
    token_status: str = "unknown"
    cost_status: str = "unknown"
    degraded_path: str | None = None
    steps: tuple[dict, ...] = ()


class SqlMultiAgentRunRecorder:
    """把执行轨迹的安全摘要写入 agent_run/agent_run_step。"""

    def __init__(
        self,
        engine: Engine,
        *,
        control_plane: LocalMultiAgentControlPlane | None = None,
    ) -> None:
        self.engine = engine
        self._agent_tools = _agent_tool_map(control_plane or build_default_control_plane())

    def save(self, outcome: ExecutionOutcome) -> str:
        _validate_trace_identity(outcome, self._agent_tools)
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
                        model_called=outcome.result.model_runtime_mode == "EXTERNAL_MODEL_APPROVED",
                        prompt_tokens=None,
                        completion_tokens=None,
                        parent_run_id=trace.parent_run_id,
                        idempotency_ref=trace.idempotency_ref,
                        release_ref=trace.release_ref,
                        execution_agent_key=outcome.result.execution_agent_key,
                        policy_ref=trace.policy_ref or outcome.result.execution_policy_ref,
                        skill_revisions=list(trace.skill_revisions),
                        tool_elapsed_ms=trace.tool_elapsed_ms,
                        retry_count=trace.retry_count,
                        model_latency_ms=trace.model_latency_ms,
                        token_status=trace.token_status,
                        cost_status=trace.cost_status,
                        degraded_path=trace.degraded_path or outcome.result.degraded_reason,
                        runtime_ref=outcome.result.model_runtime_ref or trace.runtime_ref,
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
                            tool_name=step.tool_name,
                            retry_count=step.retry_count,
                            position_no=position,
                        )
                    )
                record_agent_run_metrics(
                    connection,
                    workflow_key=trace.workflow_key,
                    execution_agent_key=outcome.result.execution_agent_key or "",
                    run_state=run_state,
                    degraded=outcome.result.degraded_reason is not None,
                    steps=(
                        {
                            "agent_key": step.agent_key,
                            "status": step.status,
                            "tool_name": step.tool_name,
                        }
                        for step in trace.steps
                    ),
                    observed_at=now,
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
                parent_run_id=str(row["parent_run_id"]) if row["parent_run_id"] else None,
                idempotency_ref=str(row["idempotency_ref"]) if row["idempotency_ref"] else None,
                release_ref=str(row["release_ref"]) if row["release_ref"] else None,
                execution_agent_key=(
                    str(row["execution_agent_key"]) if row["execution_agent_key"] else None
                ),
                policy_ref=str(row["policy_ref"]) if row["policy_ref"] else None,
                skill_revisions=tuple(str(item) for item in (row["skill_revisions"] or ())),
                tool_elapsed_ms=int(row["tool_elapsed_ms"]),
                retry_count=int(row["retry_count"]),
                model_latency_ms=(
                    int(row["model_latency_ms"]) if row["model_latency_ms"] is not None else None
                ),
                token_status=str(row["token_status"]),
                cost_status=str(row["cost_status"]),
                degraded_path=str(row["degraded_path"]) if row["degraded_path"] else None,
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
            parent_run_id=str(row["parent_run_id"]) if row["parent_run_id"] else None,
            idempotency_ref=str(row["idempotency_ref"]) if row["idempotency_ref"] else None,
            release_ref=str(row["release_ref"]) if row["release_ref"] else None,
            execution_agent_key=(
                str(row["execution_agent_key"]) if row["execution_agent_key"] else None
            ),
            policy_ref=str(row["policy_ref"]) if row["policy_ref"] else None,
            skill_revisions=tuple(str(item) for item in (row["skill_revisions"] or ())),
            tool_elapsed_ms=int(row["tool_elapsed_ms"]),
            retry_count=int(row["retry_count"]),
            model_latency_ms=(
                int(row["model_latency_ms"]) if row["model_latency_ms"] is not None else None
            ),
            token_status=str(row["token_status"]),
            cost_status=str(row["cost_status"]),
            degraded_path=str(row["degraded_path"]) if row["degraded_path"] else None,
            steps=tuple(
                {
                    "step_key": str(step["step_key"]),
                    "agent_key": str(step["agent_key"]),
                    "step_state": str(step["step_state"]),
                    "elapsed_ms": int(step["elapsed_ms"]),
                    "reason_code": step["reason_code"],
                    "tool_name": step["tool_name"],
                    "retry_count": int(step["retry_count"]),
                }
                for step in steps
            ),
        )


class InMemoryMultiAgentRunRecorder:
    """仅供 dev/test Mock 使用的进程内轨迹记录器。

    与 SQL 记录器保存完全相同的白名单摘要；进程退出即清空，不能冒充持久审计。
    这样公开合成 Mock 能验证完整执行链，而不会把测试环境误报为 PostgreSQL 已配置。
    """

    def __init__(self, *, maximum_runs: int = 50) -> None:
        self._runs: deque[RunRecord] = deque(maxlen=maximum_runs)
        self._lock = Lock()
        self._agent_tools = _agent_tool_map(build_default_control_plane())

    def save(self, outcome: ExecutionOutcome) -> str:
        _validate_trace_identity(outcome, self._agent_tools)
        trace = outcome.trace
        run_state = (
            _RUN_STATE_FAILED if outcome.result.degraded_reason is not None else _RUN_STATE_SUCCESS
        )
        run = RunRecord(
            run_id=str(uuid4()),
            workflow_key=trace.workflow_key,
            workflow_version=trace.workflow_version,
            route_intent=trace.route_intent.value,
            execution_mode=trace.execution_mode,
            answer_mode=trace.answer_mode,
            reason_code=trace.reason_code,
            run_state=run_state,
            total_elapsed_ms=trace.total_elapsed_ms,
            model_called=outcome.result.model_runtime_mode == "EXTERNAL_MODEL_APPROVED",
            created_at=datetime.now(UTC),
            parent_run_id=trace.parent_run_id,
            idempotency_ref=trace.idempotency_ref,
            release_ref=trace.release_ref,
            execution_agent_key=outcome.result.execution_agent_key,
            policy_ref=trace.policy_ref or outcome.result.execution_policy_ref,
            skill_revisions=trace.skill_revisions,
            tool_elapsed_ms=trace.tool_elapsed_ms,
            retry_count=trace.retry_count,
            model_latency_ms=trace.model_latency_ms,
            token_status=trace.token_status,
            cost_status=trace.cost_status,
            degraded_path=trace.degraded_path or outcome.result.degraded_reason,
            steps=tuple(
                {
                    "step_key": step.step_key,
                    "agent_key": step.agent_key,
                    "step_state": step.status,
                    "elapsed_ms": step.elapsed_ms,
                    "reason_code": step.reason_code,
                    "tool_name": step.tool_name,
                    "retry_count": step.retry_count,
                }
                for step in trace.steps
            ),
        )
        with self._lock:
            self._runs.appendleft(run)
        return run.run_id

    def list_runs(self, *, limit: int = 20) -> tuple[RunRecord, ...]:
        with self._lock:
            return tuple(list(self._runs)[:limit])

    def load_run(self, run_id: str) -> RunRecord | None:
        with self._lock:
            return next((run for run in self._runs if run.run_id == run_id), None)


def recorder_from_environment() -> SqlMultiAgentRunRecorder | InMemoryMultiAgentRunRecorder | None:
    """选择记录后端：Mock 用易失记录，Pilot 仅显式开关 + PostgreSQL 才持久化。"""
    load_dotenv()
    mock_enabled = os.getenv("QA_CORE_MOCK_SYSTEM_ENABLED", "false").strip().lower() == "true"
    environment = os.getenv("QA_CORE_ENV", "dev").strip().lower() or "dev"
    if mock_enabled and environment in {"dev", "test"}:
        return InMemoryMultiAgentRunRecorder()
    if os.getenv("QA_CORE_MULTI_AGENT_RECORDING_ENABLED", "false").strip().lower() != "true":
        return None
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    if not database_url:
        return None
    if not make_url(database_url).drivername.startswith("postgresql"):
        raise RuntimeError("MULTI_AGENT_RECORDING_REQUIRES_POSTGRESQL")
    return SqlMultiAgentRunRecorder(create_runtime_engine(database_url))


def _agent_tool_map(control_plane: LocalMultiAgentControlPlane) -> dict[str, frozenset[str]]:
    return {agent.agent_key: frozenset(agent.tool_names) for agent in control_plane.list_agents()}


def _validate_trace_identity(
    outcome: ExecutionOutcome,
    agent_tools: dict[str, frozenset[str]],
) -> None:
    """拒绝把未注册身份或越权工具伪装成可审计运行轨迹。"""
    root_agent = outcome.result.execution_agent_key
    if root_agent is None or root_agent not in agent_tools:
        raise MultiAgentRecordingError("AGENT_RUN_EXECUTION_AGENT_INVALID")
    for step in outcome.trace.steps:
        allowed_tools = agent_tools.get(step.agent_key)
        if allowed_tools is None:
            raise MultiAgentRecordingError("AGENT_RUN_STEP_AGENT_INVALID")
        if step.tool_name is not None and step.tool_name not in allowed_tools:
            raise MultiAgentRecordingError("AGENT_RUN_STEP_TOOL_OWNER_INVALID")
