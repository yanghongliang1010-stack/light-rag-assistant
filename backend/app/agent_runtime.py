# =============================================================================
# QA Core 模块说明：backend/app/agent_runtime.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Agent runtime boundary for QA Core and future Pi integration.

The business orchestration layer returns ``AssistantResult`` regardless of the
selected runtime.  This keeps routing, evidence, authorization and write-action
guards inside QA Core instead of coupling them to a specific agent SDK.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from threading import Event
from time import perf_counter
from typing import Protocol

from app.agent_execution_policy import _REQUIRED_TOOLS
from app.execution_identity import idempotency_ref
from app.multi_agent_engine import (
    ExecutionOutcome,
    ExecutionTrace,
    FixedGraphExecutionEngine,
    MultiAgentRouteNotRegistered,
    StepArtifact,
)
from app.observability import log_event
from app.routing import route_question
from app.service import AssistantResult, EcommerceAssistant
from app.supervisor_engine import SupervisorExecutionEngine, SupervisorNotDelegable


class AgentRuntimeConfigurationError(RuntimeError):
    """The selected runtime cannot be constructed safely."""


class AgentRuntimeUnavailable(RuntimeError):
    """The selected runtime failed without exposing provider details."""


class AgentRuntimeRecoverableError(RuntimeError):
    """可安全降级的运行时依赖失败；正文不得包含提供方或用户内容。"""


@dataclass(frozen=True)
class AgentRuntimeRequest:
    session_id: str
    question: str
    # 仅传递进程内取消信号；不序列化、不写入轨迹，也不包含任何业务正文。
    cancellation: Event | None = None
    # SSE 客户端轮次 UUID 仅作为本轮与重试的幂等引用来源；运行记录只持久化摘要。
    idempotency_key: str | None = None

    def __post_init__(self) -> None:
        if not self.session_id.strip():
            raise ValueError("session_id 不能为空。")
        if not self.question.strip():
            raise ValueError("question 不能为空。")
        if self.idempotency_key is not None:
            idempotency_ref(self.idempotency_key)


@dataclass(frozen=True)
class AgentRuntimeExecution:
    result: AssistantResult
    runtime_name: str
    runtime_ref: str


_POLICY_FALLBACK_BLOCKED = "AGENT_POLICY_FALLBACK_BLOCKED"


class AgentRuntimeAdapter(Protocol):
    """Uniform entry point used by the FastAPI chat endpoint."""

    def run(self, request: AgentRuntimeRequest) -> AgentRuntimeExecution: ...


class PiRuntimeGateway(Protocol):
    """Transport-neutral Pi bridge implemented outside the business layer."""

    runtime_ref: str

    def run(self, request: AgentRuntimeRequest) -> AssistantResult: ...


class FallbackRuntimeAdapter:
    """Run the existing deterministic QA Core orchestration directly."""

    runtime_name = "qa_core"
    runtime_ref = "qa-core-native-v1"

    def __init__(self, assistant: EcommerceAssistant) -> None:
        self._assistant = assistant

    def run(self, request: AgentRuntimeRequest) -> AgentRuntimeExecution:
        result = self._assistant.handle(request.session_id, request.question)
        return AgentRuntimeExecution(
            result=result,
            runtime_name=self.runtime_name,
            runtime_ref=self.runtime_ref,
        )


class PiRuntimeAdapter:
    """Translate a Pi gateway result into the stable QA Core runtime contract.

    The adapter deliberately does not import a Pi package.  QA Core is Python,
    while the supported Pi SDK is a Node.js/TypeScript package; the concrete
    gateway can therefore use a separately supervised RPC process without
    leaking Pi types into routing, evidence or API modules.
    """

    runtime_name = "pi"

    def __init__(
        self,
        gateway: PiRuntimeGateway,
        fallback_assistant: EcommerceAssistant | None = None,
        fallback_supervisor: SupervisorExecutionEngine | None = None,
        recorder=None,
    ) -> None:
        self._gateway = gateway
        self._fallback_assistant = fallback_assistant
        self._fallback_supervisor = fallback_supervisor
        self._recorder = recorder

    def run(self, request: AgentRuntimeRequest) -> AgentRuntimeExecution:
        started_at = perf_counter()
        try:
            result = self._gateway.run(request)
        except AgentRuntimeRecoverableError as error:
            return self._fallback_or_raise(request, error)
        except AgentRuntimeUnavailable as error:
            return self._fallback_or_raise(request, error)
        except Exception as error:
            log_event(
                "agent.runtime_failed",
                component="agent_runtime",
                runtime_name=self.runtime_name,
                outcome="failed",
            )
            return self._fallback_or_raise(request, error)
        execution = AgentRuntimeExecution(
            result=result,
            runtime_name=self.runtime_name,
            runtime_ref=self._gateway.runtime_ref,
        )
        return self._record_model_turn(
            execution,
            elapsed_ms=round((perf_counter() - started_at) * 1000),
            idempotency_key=request.idempotency_key,
        )

    def _record_model_turn(
        self,
        execution: AgentRuntimeExecution,
        *,
        elapsed_ms: int,
        idempotency_key: str | None,
    ) -> AgentRuntimeExecution:
        """记录 Pi 已调用工具的白名单摘要；不保存问题、提示词、正文或思维链。"""
        if self._recorder is None:
            return execution
        result = execution.result
        tool_names = tuple(result.tool_names or ((result.tool_name,) if result.tool_name else ()))
        agent_key = result.execution_agent_key or "coordinator"
        if result.execution_agent_key is None:
            result = replace(
                result,
                execution_agent_key=agent_key,
                execution_workflow_key=result.execution_workflow_key or "pi-tool-assisted",
            )
            execution = replace(execution, result=result)
        steps = tuple(
            StepArtifact(
                step_key=name,
                agent_key=agent_key,
                status="ok",
                elapsed_ms=0,
                tool_name=name,
            )
            for name in tool_names
        ) or (StepArtifact(step_key="model-turn", agent_key=agent_key, status="ok", elapsed_ms=0),)
        run_id = self._recorder.save(
            ExecutionOutcome(
                result=result,
                trace=ExecutionTrace(
                    workflow_key=result.execution_workflow_key or "pi-tool-assisted",
                    workflow_version="v1",
                    route_intent=result.decision.intent,
                    reason_code=result.decision.reason_code,
                    execution_mode="pi_tool_assisted",
                    answer_mode=result.answer_mode,
                    steps=steps,
                    total_elapsed_ms=elapsed_ms,
                    completed_at=datetime.now(UTC),
                    idempotency_ref=idempotency_ref(idempotency_key),
                    runtime_ref=self._gateway.runtime_ref,
                    policy_ref=result.execution_policy_ref,
                    tool_elapsed_ms=0,
                    model_latency_ms=elapsed_ms,
                    token_status="unknown",
                    cost_status="unknown",
                    degraded_path=result.degraded_reason,
                ),
            )
        )
        return replace(execution, result=replace(execution.result, agent_run_id=run_id))

    def _fallback_or_raise(
        self,
        request: AgentRuntimeRequest,
        error: Exception,
    ) -> AgentRuntimeExecution:
        """模型/sidecar 暂不可用时保留业务可用性，不把临时依赖故障暴露给页面。"""
        if self._fallback_supervisor is None and self._fallback_assistant is None:
            raise AgentRuntimeUnavailable("PI_RUNTIME_UNAVAILABLE") from error
        # Pi 只是一层模型/工具决策运行时；它的可恢复失败不能把已经具备的
        # 域工具能力降级回只懂零售基础问答的旧助手。优先走同一份 Supervisor
        # 固定图，确保报销、商机、退款和商品分析仍通过只读 Mock Tool 得到事实。
        if self._fallback_supervisor is not None:
            try:
                supervisor_request = dict(
                    session_id=request.session_id,
                    question=request.question,
                    prefer_tool_delegation=True,
                )
                # 保持没有流式取消信号的既有调用合同；有信号时才向 Supervisor
                # 传递，避免把内部实现参数泄漏给旧适配器/替身。
                if request.cancellation is not None:
                    supervisor_request["cancellation"] = request.cancellation
                if request.idempotency_key is not None:
                    supervisor_request["idempotency_key"] = request.idempotency_key
                fallback = self._fallback_supervisor.run(**supervisor_request).result
            except SupervisorNotDelegable as supervisor_error:
                log_event(
                    "agent.supervisor_fallback_not_delegable",
                    component="agent_runtime",
                    outcome="degraded",
                    reason_code=_safe_supervisor_reason_code(supervisor_error),
                )
                if self._fallback_assistant is None:
                    raise AgentRuntimeUnavailable("PI_RUNTIME_UNAVAILABLE") from error
                fallback = _policy_bounded_fallback(
                    self._fallback_assistant,
                    request,
                    delegation_unavailable=True,
                )
            except Exception:
                if self._fallback_assistant is None:
                    raise AgentRuntimeUnavailable("PI_RUNTIME_UNAVAILABLE") from error
                fallback = _policy_bounded_fallback(self._fallback_assistant, request)
        else:
            fallback = _policy_bounded_fallback(self._fallback_assistant, request)
        log_event(
            "agent.runtime_fallback",
            component="agent_runtime",
            outcome="degraded",
            reason_code=(
                _safe_runtime_reason_code(error)
                if isinstance(error, AgentRuntimeRecoverableError)
                else "PI_RUNTIME_UNAVAILABLE"
            ),
        )
        return AgentRuntimeExecution(
            result=replace(
                fallback,
                answer_mode="pi_local_fallback",
                model_runtime_ref=self._gateway.runtime_ref,
                model_runtime_mode="FALLBACK_LOCAL",
                degraded_reason="PI_RUNTIME_UNAVAILABLE",
            ),
            runtime_name=self.runtime_name,
            runtime_ref=self._gateway.runtime_ref,
        )


class SupervisorRuntimeAdapter:
    """Supervisor 运行时：固定图优先，委派不可用时回退 QA Core。"""

    def __init__(
        self,
        assistant: EcommerceAssistant,
        engine: SupervisorExecutionEngine,
    ) -> None:
        self._assistant = assistant
        self._engine = engine
        self.runtime_name = engine.runtime_name
        self.runtime_ref = engine.runtime_ref

    def run(self, request: AgentRuntimeRequest) -> AgentRuntimeExecution:
        try:
            outcome = self._engine.run(
                session_id=request.session_id,
                question=request.question,
                cancellation=request.cancellation,
                idempotency_key=request.idempotency_key,
            )
        except (SupervisorNotDelegable, MultiAgentRouteNotRegistered):
            result = _policy_bounded_fallback(self._assistant, request)
            return AgentRuntimeExecution(
                result=result,
                runtime_name="qa_core",
                runtime_ref=FallbackRuntimeAdapter.runtime_ref,
            )
        except Exception as error:
            log_event(
                "agent.runtime_failed",
                component="agent_runtime",
                runtime_name=self.runtime_name,
                outcome="failed",
            )
            raise AgentRuntimeUnavailable("SUPERVISOR_RUNTIME_UNAVAILABLE") from error
        return AgentRuntimeExecution(
            result=outcome.result,
            runtime_name=self.runtime_name,
            runtime_ref=self.runtime_ref,
        )


class MultiAgentFixedGraphRuntimeAdapter:
    """以固定图执行，路由未注册时回退既有 QA Core 处理。"""

    def __init__(
        self,
        assistant: EcommerceAssistant,
        engine: FixedGraphExecutionEngine,
    ) -> None:
        self._assistant = assistant
        self._engine = engine
        self.runtime_name = engine.runtime_name
        self.runtime_ref = engine.runtime_ref

    def run(self, request: AgentRuntimeRequest) -> AgentRuntimeExecution:
        try:
            outcome: ExecutionOutcome = self._engine.run(
                session_id=request.session_id,
                question=request.question,
                cancellation=request.cancellation,
                idempotency_key=request.idempotency_key,
            )
        except MultiAgentRouteNotRegistered:
            result = _policy_bounded_fallback(self._assistant, request)
            return AgentRuntimeExecution(
                result=result,
                runtime_name="qa_core",
                runtime_ref=FallbackRuntimeAdapter.runtime_ref,
            )
        except Exception as error:
            log_event(
                "agent.runtime_failed",
                component="agent_runtime",
                runtime_name=self.runtime_name,
                outcome="failed",
            )
            raise AgentRuntimeUnavailable("MULTI_AGENT_RUNTIME_UNAVAILABLE") from error
        return AgentRuntimeExecution(
            result=outcome.result,
            runtime_name=self.runtime_name,
            runtime_ref=self.runtime_ref,
        )


def runtime_from_environment(
    assistant: EcommerceAssistant,
    *,
    pi_gateway: PiRuntimeGateway | None = None,
    run_recorder=None,
    multi_agent_engine: FixedGraphExecutionEngine | None = None,
    supervisor_engine: SupervisorExecutionEngine | None = None,
) -> AgentRuntimeAdapter:
    """Select a runtime without silently changing execution semantics."""
    mode = os.getenv("QA_CORE_AGENT_RUNTIME", "qa_core").strip().lower() or "qa_core"
    if mode == "qa_core":
        return FallbackRuntimeAdapter(assistant)
    if mode == "multi_agent":
        if multi_agent_engine is None:
            raise AgentRuntimeConfigurationError("MULTI_AGENT_ENGINE_NOT_CONFIGURED")
        return MultiAgentFixedGraphRuntimeAdapter(assistant, multi_agent_engine)
    if mode == "supervisor":
        if supervisor_engine is None:
            raise AgentRuntimeConfigurationError("SUPERVISOR_ENGINE_NOT_CONFIGURED")
        return SupervisorRuntimeAdapter(assistant, supervisor_engine)
    if mode == "pi":
        if pi_gateway is None:
            raise AgentRuntimeConfigurationError("PI_RUNTIME_GATEWAY_NOT_CONFIGURED")
        return PiRuntimeAdapter(
            pi_gateway,
            fallback_assistant=assistant,
            fallback_supervisor=supervisor_engine,
            recorder=run_recorder,
        )
    raise AgentRuntimeConfigurationError("QA_CORE_AGENT_RUNTIME_INVALID")


def _safe_runtime_reason_code(error: AgentRuntimeRecoverableError) -> str:
    candidate = str(error)
    return (
        candidate if re.fullmatch(r"[A-Z][A-Z0-9_]{2,80}", candidate) else "PI_RUNTIME_UNAVAILABLE"
    )


def _policy_bounded_fallback(
    assistant: EcommerceAssistant,
    request: AgentRuntimeRequest,
    *,
    delegation_unavailable: bool = False,
) -> AssistantResult:
    """只允许无工具意图退回旧助手，避免降级绕过 Tool Gateway。

    多 Agent/Pi 运行时发生可恢复故障时，旧助手可能直接访问业务服务。
    对需要受控 Tool 的意图，这会绕过 ``AgentExecutionPolicy`` 和
    ``ToolRegistry`` 的最小权限检查；因此必须拒绝，而不是以可用性为由扩大
    权限。系统说明等无工具意图仍可使用既有本地回答。
    """
    resolved_question = _resolve_question_for_policy(assistant, request)
    decision = route_question(resolved_question)
    if not _REQUIRED_TOOLS.get(decision.intent, frozenset()):
        return assistant.handle(request.session_id, request.question)
    log_event(
        "agent.policy_fallback_blocked",
        component="agent_runtime",
        outcome="degraded",
        reason_code=_POLICY_FALLBACK_BLOCKED,
        intent=decision.intent.value,
    )
    answer = (
        "当前问题无法安全映射为可执行的只读查询，未调用业务工具。请补充查询对象或范围后重试。"
        if delegation_unavailable
        else "当前受控 Agent 策略不可用，为避免绕过最小权限，本轮未调用业务工具。请稍后重试。"
    )
    return AssistantResult(
        answer=answer,
        sources=[],
        decision=decision,
        session_id=request.session_id,
        resolved_question=resolved_question,
        answer_mode="evidence_unavailable",
        degraded_reason=_POLICY_FALLBACK_BLOCKED,
    )


def _resolve_question_for_policy(
    assistant: EcommerceAssistant, request: AgentRuntimeRequest
) -> str:
    """复用低风险会话消歧；替身不具备 Memory 时安全回退原问题。"""
    memory = getattr(assistant, "memory", None)
    resolver = getattr(memory, "resolve", None)
    if callable(resolver):
        try:
            resolved = resolver(request.session_id, request.question)
        except Exception:
            resolved = None
        if isinstance(resolved, str) and resolved.strip():
            return resolved
    return request.question


def _safe_supervisor_reason_code(error: SupervisorNotDelegable) -> str:
    candidate = str(error)
    return (
        candidate
        if re.fullmatch(r"[A-Z][A-Z0-9_]{2,80}", candidate)
        else "SUPERVISOR_NOT_DELEGABLE"
    )
