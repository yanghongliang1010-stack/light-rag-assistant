"""Agent runtime boundary for QA Core and future Pi integration.

The business orchestration layer returns ``AssistantResult`` regardless of the
selected runtime.  This keeps routing, evidence, authorization and write-action
guards inside QA Core instead of coupling them to a specific agent SDK.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Protocol

from app.multi_agent_engine import (
    ExecutionOutcome,
    FixedGraphExecutionEngine,
    MultiAgentRouteNotRegistered,
)
from app.observability import log_event
from app.service import AssistantResult, EcommerceAssistant
from app.supervisor_engine import SupervisorExecutionEngine, SupervisorNotDelegable


class AgentRuntimeConfigurationError(RuntimeError):
    """The selected runtime cannot be constructed safely."""


class AgentRuntimeUnavailable(RuntimeError):
    """The selected runtime failed without exposing provider details."""


@dataclass(frozen=True)
class AgentRuntimeRequest:
    session_id: str
    question: str

    def __post_init__(self) -> None:
        if not self.session_id.strip():
            raise ValueError("session_id 不能为空。")
        if not self.question.strip():
            raise ValueError("question 不能为空。")


@dataclass(frozen=True)
class AgentRuntimeExecution:
    result: AssistantResult
    runtime_name: str
    runtime_ref: str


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

    def __init__(self, gateway: PiRuntimeGateway) -> None:
        self._gateway = gateway

    def run(self, request: AgentRuntimeRequest) -> AgentRuntimeExecution:
        try:
            result = self._gateway.run(request)
        except AgentRuntimeUnavailable:
            raise
        except Exception as error:
            log_event(
                "agent.runtime_failed",
                component="agent_runtime",
                runtime_name=self.runtime_name,
                outcome="failed",
            )
            raise AgentRuntimeUnavailable("PI_RUNTIME_UNAVAILABLE") from error
        return AgentRuntimeExecution(
            result=result,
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
            outcome = self._engine.run(session_id=request.session_id, question=request.question)
        except (SupervisorNotDelegable, MultiAgentRouteNotRegistered):
            result = self._assistant.handle(request.session_id, request.question)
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
                session_id=request.session_id, question=request.question
            )
        except MultiAgentRouteNotRegistered:
            result = self._assistant.handle(request.session_id, request.question)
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
        return PiRuntimeAdapter(pi_gateway)
    raise AgentRuntimeConfigurationError("QA_CORE_AGENT_RUNTIME_INVALID")
