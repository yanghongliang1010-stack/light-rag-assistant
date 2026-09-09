import os
import unittest
from unittest.mock import Mock, patch

from app.agent_runtime import (
    AgentRuntimeConfigurationError,
    AgentRuntimeRequest,
    AgentRuntimeUnavailable,
    FallbackRuntimeAdapter,
    PiRuntimeAdapter,
    runtime_from_environment,
)
from app.routing import Intent, RouteDecision
from app.service import AssistantResult


def _assistant_result() -> AssistantResult:
    return AssistantResult(
        answer="受控回答",
        sources=[],
        decision=RouteDecision(
            intent=Intent.RAG_DOCUMENT,
            confidence=0.9,
            reason="授权文档检索",
            reason_code="AUTHORIZED_DOCUMENT_REQUIRED",
        ),
        session_id="session-1",
        resolved_question="售后规则是什么？",
        answer_mode="authorized_rag",
    )


class AgentRuntimeTests(unittest.TestCase):
    def test_fallback_runtime_delegates_to_existing_orchestrator(self) -> None:
        assistant = Mock()
        assistant.handle.return_value = _assistant_result()

        execution = FallbackRuntimeAdapter(assistant).run(
            AgentRuntimeRequest(session_id="session-1", question="售后规则是什么？")
        )

        assistant.handle.assert_called_once_with("session-1", "售后规则是什么？")
        self.assertEqual(execution.runtime_name, "qa_core")
        self.assertEqual(execution.runtime_ref, "qa-core-native-v1")
        self.assertEqual(execution.result.answer, "受控回答")

    def test_pi_runtime_keeps_business_result_contract(self) -> None:
        gateway = Mock()
        gateway.runtime_ref = "pi-rpc-contract-v1"
        gateway.run.return_value = _assistant_result()

        execution = PiRuntimeAdapter(gateway).run(
            AgentRuntimeRequest(session_id="session-1", question="售后规则是什么？")
        )

        self.assertEqual(execution.runtime_name, "pi")
        self.assertEqual(execution.runtime_ref, "pi-rpc-contract-v1")
        self.assertEqual(execution.result.decision.intent, Intent.RAG_DOCUMENT)

    def test_pi_runtime_maps_transport_failure_to_stable_error(self) -> None:
        gateway = Mock()
        gateway.runtime_ref = "pi-rpc-contract-v1"
        gateway.run.side_effect = OSError("private provider detail")

        with self.assertRaisesRegex(AgentRuntimeUnavailable, "PI_RUNTIME_UNAVAILABLE"):
            PiRuntimeAdapter(gateway).run(
                AgentRuntimeRequest(session_id="session-1", question="售后规则是什么？")
            )

    def test_runtime_factory_defaults_to_qa_core(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            runtime = runtime_from_environment(Mock())
        self.assertIsInstance(runtime, FallbackRuntimeAdapter)

    def test_runtime_factory_refuses_pi_without_gateway(self) -> None:
        with patch.dict(os.environ, {"QA_CORE_AGENT_RUNTIME": "pi"}, clear=True):
            with self.assertRaisesRegex(
                AgentRuntimeConfigurationError, "PI_RUNTIME_GATEWAY_NOT_CONFIGURED"
            ):
                runtime_from_environment(Mock())

    def test_runtime_factory_refuses_unknown_mode(self) -> None:
        with patch.dict(os.environ, {"QA_CORE_AGENT_RUNTIME": "unknown"}, clear=True):
            with self.assertRaisesRegex(
                AgentRuntimeConfigurationError, "QA_CORE_AGENT_RUNTIME_INVALID"
            ):
                runtime_from_environment(Mock())

    def test_runtime_factory_refuses_multi_agent_without_engine(self) -> None:
        with patch.dict(os.environ, {"QA_CORE_AGENT_RUNTIME": "multi_agent"}, clear=True):
            with self.assertRaisesRegex(
                AgentRuntimeConfigurationError, "MULTI_AGENT_ENGINE_NOT_CONFIGURED"
            ):
                runtime_from_environment(Mock())

    def test_multi_agent_runtime_falls_back_to_qa_core_when_route_unregistered(self) -> None:
        from app.multi_agent_engine import MultiAgentRouteNotRegistered

        engine = Mock()
        engine.runtime_name = "multi_agent_fixed_graph"
        engine.runtime_ref = "multi-agent-fixed-graph-v1"
        engine.run.side_effect = MultiAgentRouteNotRegistered(Intent.RAG_DOCUMENT, "X")
        assistant = Mock()
        assistant.handle.return_value = _assistant_result()

        from app.agent_runtime import MultiAgentFixedGraphRuntimeAdapter

        execution = MultiAgentFixedGraphRuntimeAdapter(assistant, engine).run(
            AgentRuntimeRequest(session_id="session-1", question="售后规则是什么？")
        )

        self.assertEqual(execution.runtime_name, "qa_core")
        assistant.handle.assert_called_once()
        self.assertEqual(execution.result.answer_mode, "authorized_rag")


if __name__ == "__main__":
    unittest.main()
