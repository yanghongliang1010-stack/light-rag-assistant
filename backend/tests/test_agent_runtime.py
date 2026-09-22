# =============================================================================
# QA Core 模块说明：backend/tests/test_agent_runtime.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import os
import unittest
from unittest.mock import Mock, patch

from app.agent_runtime import (
    AgentRuntimeConfigurationError,
    AgentRuntimeRequest,
    AgentRuntimeUnavailable,
    FallbackRuntimeAdapter,
    MultiAgentFixedGraphRuntimeAdapter,
    PiRuntimeAdapter,
    SupervisorRuntimeAdapter,
    runtime_from_environment,
)
from app.multi_agent_engine import MultiAgentRouteNotRegistered
from app.pi_rpc_gateway import PiRpcGatewayError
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

    def test_pi_runtime_records_only_safe_model_tool_trace(self) -> None:
        gateway = Mock()
        gateway.runtime_ref = "pi-rpc-contract-v1"
        result = _assistant_result()
        result = result.__class__(
            **{
                **result.__dict__,
                "tool_names": ("get_product",),
                "model_runtime_mode": "EXTERNAL_MODEL_APPROVED",
                "model_runtime_ref": "deepseek/deepseek-v4-flash",
            }
        )
        gateway.run.return_value = result
        recorder = Mock()

        PiRuntimeAdapter(gateway, recorder=recorder).run(
            AgentRuntimeRequest(session_id="session-1", question="售后规则是什么？")
        )

        outcome = recorder.save.call_args.args[0]
        self.assertEqual(outcome.trace.workflow_key, "pi-tool-assisted")
        self.assertEqual(outcome.trace.steps[0].step_key, "get_product")
        self.assertNotIn("售后规则", str(outcome.trace))

    def test_pi_runtime_maps_transport_failure_to_stable_error(self) -> None:
        gateway = Mock()
        gateway.runtime_ref = "pi-rpc-contract-v1"
        gateway.run.side_effect = OSError("private provider detail")

        with self.assertRaisesRegex(AgentRuntimeUnavailable, "PI_RUNTIME_UNAVAILABLE"):
            PiRuntimeAdapter(gateway).run(
                AgentRuntimeRequest(session_id="session-1", question="售后规则是什么？")
            )

    def test_pi_runtime_uses_local_controlled_fallback_for_recoverable_failure(self) -> None:
        gateway = Mock()
        gateway.runtime_ref = "pi-rpc-contract-v1"
        gateway.run.side_effect = PiRpcGatewayError("PI_RPC_SIDECAR_UNAVAILABLE")
        assistant = Mock()
        assistant.handle.return_value = _assistant_result()

        execution = PiRuntimeAdapter(gateway, fallback_assistant=assistant).run(
            AgentRuntimeRequest(session_id="session-1", question="你能做什么？")
        )

        assistant.handle.assert_called_once_with("session-1", "你能做什么？")
        self.assertEqual(execution.runtime_name, "pi")
        self.assertEqual(execution.result.answer_mode, "pi_local_fallback")
        self.assertEqual(execution.result.model_runtime_mode, "FALLBACK_LOCAL")
        self.assertEqual(execution.result.degraded_reason, "PI_RUNTIME_UNAVAILABLE")

    def test_pi_runtime_prefers_supervisor_fallback_for_domain_tool_queries(self) -> None:
        gateway = Mock()
        gateway.runtime_ref = "pi-rpc-contract-v1"
        gateway.run.side_effect = PiRpcGatewayError("PI_RPC_SIDECAR_TIMEOUT")
        supervisor = Mock()
        supervisor.run.return_value = Mock(result=_assistant_result())
        assistant = Mock()

        execution = PiRuntimeAdapter(
            gateway,
            fallback_assistant=assistant,
            fallback_supervisor=supervisor,
        ).run(AgentRuntimeRequest(session_id="session-1", question="报销单 EXP-10001 状态"))

        supervisor.run.assert_called_once_with(
            session_id="session-1",
            question="报销单 EXP-10001 状态",
            prefer_tool_delegation=True,
        )
        assistant.handle.assert_not_called()
        self.assertEqual(execution.result.answer_mode, "pi_local_fallback")

    def test_pi_runtime_fallback_keeps_inventory_list_on_the_tool_gateway(self) -> None:
        gateway = Mock()
        gateway.runtime_ref = "pi-rpc-contract-v1"
        gateway.run.side_effect = PiRpcGatewayError("PI_RUNTIME_TOOL_CALL_REQUIRED")
        inventory_result = AssistantResult(
            answer="当前有库存商品：P1001 轻羽降噪耳机（库存 28）。",
            sources=[],
            decision=RouteDecision(
                intent=Intent.INVENTORY_QUERY,
                confidence=0.95,
                reason="库存清单工具已调用",
                reason_code="SUPERVISOR_DELEGATED",
            ),
            session_id="session-1",
            resolved_question="库存还剩哪些商品？",
            tool_name="list_inventory",
            answer_mode="supervised_tool",
            execution_agent_key="product-evidence",
        )
        supervisor = Mock()
        supervisor.run.return_value = Mock(result=inventory_result)
        assistant = Mock()

        execution = PiRuntimeAdapter(
            gateway,
            fallback_assistant=assistant,
            fallback_supervisor=supervisor,
        ).run(AgentRuntimeRequest(session_id="session-1", question="库存还剩哪些商品？"))

        supervisor.run.assert_called_once_with(
            session_id="session-1",
            question="库存还剩哪些商品？",
            prefer_tool_delegation=True,
        )
        assistant.handle.assert_not_called()
        self.assertEqual(execution.result.tool_name, "list_inventory")
        self.assertEqual(execution.result.answer_mode, "pi_local_fallback")

    def test_pi_runtime_uses_local_controlled_fallback_for_unexpected_failure(self) -> None:
        gateway = Mock()
        gateway.runtime_ref = "pi-rpc-contract-v1"
        gateway.run.side_effect = OSError("provider socket reset")
        assistant = Mock()
        assistant.handle.return_value = _assistant_result()

        execution = PiRuntimeAdapter(gateway, fallback_assistant=assistant).run(
            AgentRuntimeRequest(session_id="session-1", question="你能做什么？")
        )

        assistant.handle.assert_called_once_with("session-1", "你能做什么？")
        self.assertEqual(execution.result.answer_mode, "pi_local_fallback")
        self.assertEqual(execution.result.degraded_reason, "PI_RUNTIME_UNAVAILABLE")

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
        engine = Mock()
        engine.runtime_name = "multi_agent_fixed_graph"
        engine.runtime_ref = "multi-agent-fixed-graph-v1"
        engine.run.side_effect = MultiAgentRouteNotRegistered(Intent.SYSTEM_INFO, "X")
        assistant = Mock()
        assistant.handle.return_value = _assistant_result()

        execution = MultiAgentFixedGraphRuntimeAdapter(assistant, engine).run(
            AgentRuntimeRequest(session_id="session-1", question="你能做什么？")
        )

        self.assertEqual(execution.runtime_name, "qa_core")
        assistant.handle.assert_called_once()
        self.assertEqual(execution.result.answer_mode, "authorized_rag")

    def test_tool_backed_fallback_is_blocked_instead_of_calling_legacy_assistant(self) -> None:
        engine = Mock()
        engine.runtime_name = "multi_agent_fixed_graph"
        engine.runtime_ref = "multi-agent-fixed-graph-v1"
        engine.run.side_effect = MultiAgentRouteNotRegistered(Intent.PRODUCT_QUERY, "X")
        assistant = Mock()

        execution = MultiAgentFixedGraphRuntimeAdapter(assistant, engine).run(
            AgentRuntimeRequest(session_id="session-1", question="P1001 多少钱？")
        )

        assistant.handle.assert_not_called()
        self.assertEqual(execution.result.answer_mode, "evidence_unavailable")
        self.assertEqual(execution.result.degraded_reason, "AGENT_POLICY_FALLBACK_BLOCKED")

    def test_supervisor_tool_backed_fallback_is_blocked(self) -> None:
        engine = Mock()
        engine.runtime_name = "multi_agent_supervisor"
        engine.runtime_ref = "multi-agent-supervisor-v1"
        engine.run.side_effect = MultiAgentRouteNotRegistered(Intent.PRODUCT_QUERY, "X")
        assistant = Mock()

        execution = SupervisorRuntimeAdapter(assistant, engine).run(
            AgentRuntimeRequest(session_id="session-1", question="P1001 多少钱？")
        )

        assistant.handle.assert_not_called()
        self.assertEqual(execution.result.degraded_reason, "AGENT_POLICY_FALLBACK_BLOCKED")

    def test_pi_tool_backed_fallback_is_blocked_when_supervisor_is_unavailable(self) -> None:
        gateway = Mock()
        gateway.runtime_ref = "pi-rpc-contract-v1"
        gateway.run.side_effect = PiRpcGatewayError("PI_RPC_SIDECAR_TIMEOUT")
        supervisor = Mock()
        supervisor.run.side_effect = RuntimeError("synthetic supervisor failure")
        assistant = Mock()

        execution = PiRuntimeAdapter(
            gateway,
            fallback_assistant=assistant,
            fallback_supervisor=supervisor,
        ).run(AgentRuntimeRequest(session_id="session-1", question="P1001 多少钱？"))

        assistant.handle.assert_not_called()
        self.assertEqual(execution.result.degraded_reason, "PI_RUNTIME_UNAVAILABLE")
        self.assertEqual(execution.result.answer_mode, "pi_local_fallback")


if __name__ == "__main__":
    unittest.main()
