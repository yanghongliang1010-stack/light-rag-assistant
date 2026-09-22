# =============================================================================
# QA Core 模块说明：backend/tests/test_pi_rpc_gateway.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Pi RPC Gateway 合同：状态探针与 Mock 边界内的业务单轮。"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app.agent_runtime import AgentRuntimeRequest, AgentRuntimeUnavailable, PiRuntimeAdapter
from app.memory import ConversationMemory
from app.mock_system import build_mock_system_services
from app.pi_rpc_gateway import (
    PiExternalModelConfig,
    PiRpcGateway,
    PiRpcGatewayError,
    pi_external_model_config_from_environment,
    pi_gateway_from_environment,
)
from app.tool_registry import ToolRegistry, create_read_only_tool_registry


class PiRpcGatewayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.runtime_root = Path(self.directory.name)
        (self.runtime_root / "scripts").mkdir()
        (self.runtime_root / "scripts" / "rpc-gateway.mjs").write_text("// test", encoding="utf-8")
        (self.runtime_root / "scripts" / "rpc-model-probe-gateway.mjs").write_text(
            "// test", encoding="utf-8"
        )
        (self.runtime_root / "scripts" / "rpc-business-turn-gateway.mjs").write_text(
            "// test", encoding="utf-8"
        )

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_state_probe_uses_only_get_state_and_returns_safe_summary(self) -> None:
        captured: dict[str, object] = {}

        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            captured.update({"args": args, **kwargs})
            request = json.loads(str(kwargs["input"]))
            stdout = json.dumps(
                {
                    "id": request["id"],
                    "type": "response",
                    "command": "get_state",
                    "success": True,
                    "data": {
                        "modelConfigured": False,
                        "modelProvider": None,
                        "modelId": None,
                        "noBuiltinTools": True,
                        "noSession": True,
                        "offline": True,
                        "extensionLoaded": True,
                    },
                }
            )
            return subprocess.CompletedProcess(args[0], 0, stdout=f"{stdout}\n", stderr="")

        gateway = PiRpcGateway(runtime_root=self.runtime_root, runner=runner)
        state = gateway.get_state()

        self.assertFalse(state.model_configured)
        self.assertIsNone(state.model_provider)
        self.assertIsNone(state.model_id)
        self.assertTrue(state.no_builtin_tools)
        self.assertTrue(state.no_session)
        self.assertTrue(state.offline)
        self.assertTrue(state.extension_loaded)
        sent = json.loads(str(captured["input"]))
        self.assertEqual(sent["type"], "get_state")
        self.assertNotIn("question", sent)

    def test_business_turn_timeout_is_bounded_and_opens_circuit_after_two_failures(self) -> None:
        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            raise subprocess.TimeoutExpired(cmd=args[0], timeout=float(kwargs["timeout"]))

        gateway = PiRpcGateway(
            runtime_root=self.runtime_root,
            runner=runner,
            tool_registry=ToolRegistry(),
            model_config=PiExternalModelConfig(provider="deepseek", model_id="deepseek-v4-flash"),
            business_turn_timeout_seconds=999,
        )
        gateway._tool_bridge_socket = lambda: None  # type: ignore[method-assign]
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-only-key"}):
            for _ in range(2):
                with self.assertRaisesRegex(PiRpcGatewayError, "PI_RPC_SIDECAR_TIMEOUT"):
                    gateway.run_business_turn(
                        question="公开合成测试", outbound_domain="public_synthetic"
                    )
            with self.assertRaisesRegex(PiRpcGatewayError, "PI_RUNTIME_CIRCUIT_OPEN"):
                gateway.run_business_turn(
                    question="公开合成测试", outbound_domain="public_synthetic"
                )

    def test_state_probe_only_passes_a_tool_bridge_socket_when_registry_is_supplied(self) -> None:
        captured: dict[str, object] = {}

        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            captured.update({"args": args, **kwargs})
            request = json.loads(str(kwargs["input"]))
            stdout = json.dumps(
                {
                    "id": request["id"],
                    "type": "response",
                    "command": "get_state",
                    "success": True,
                    "data": {
                        "modelConfigured": False,
                        "modelProvider": None,
                        "modelId": None,
                        "noBuiltinTools": True,
                        "noSession": True,
                        "offline": True,
                        "extensionLoaded": True,
                    },
                }
            )
            return subprocess.CompletedProcess(args[0], 0, stdout=f"{stdout}\n", stderr="")

        gateway = PiRpcGateway(runtime_root=self.runtime_root, runner=runner)
        gateway.get_state()
        self.assertNotIn("QA_CORE_PI_TOOL_BRIDGE_SOCKET", captured["env"])

    def test_state_probe_passes_only_enabled_deepseek_configuration_to_sidecar(self) -> None:
        captured: dict[str, object] = {}

        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            captured.update({"args": args, **kwargs})
            request = json.loads(str(kwargs["input"]))
            stdout = json.dumps(
                {
                    "id": request["id"],
                    "type": "response",
                    "command": "get_state",
                    "success": True,
                    "data": {
                        "modelConfigured": True,
                        "modelProvider": "deepseek",
                        "modelId": "deepseek-v4-flash",
                        "noBuiltinTools": True,
                        "noSession": True,
                        "offline": True,
                        "extensionLoaded": True,
                    },
                }
            )
            return subprocess.CompletedProcess(args[0], 0, stdout=f"{stdout}\n", stderr="")

        with patch.dict(
            os.environ,
            {"DEEPSEEK_API_KEY": "test-deepseek-key", "OPENAI_API_KEY": "must-not-forward"},
            clear=True,
        ):
            PiRpcGateway(
                runtime_root=self.runtime_root,
                runner=runner,
                model_config=PiExternalModelConfig(
                    provider="deepseek", model_id="deepseek-v4-flash"
                ),
            ).get_state()

        environment = captured["env"]
        self.assertEqual(environment["QA_CORE_PI_MODEL_PROVIDER"], "deepseek")
        self.assertEqual(environment["QA_CORE_PI_MODEL_ID"], "deepseek-v4-flash")
        self.assertEqual(environment["DEEPSEEK_API_KEY"], "test-deepseek-key")
        self.assertNotIn("OPENAI_API_KEY", environment)

    def test_state_probe_creates_and_cleans_up_private_bridge_for_registry(self) -> None:
        captured: dict[str, object] = {}

        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            captured.update({"args": args, **kwargs})
            request = json.loads(str(kwargs["input"]))
            stdout = json.dumps(
                {
                    "id": request["id"],
                    "type": "response",
                    "command": "get_state",
                    "success": True,
                    "data": {
                        "modelConfigured": False,
                        "modelProvider": None,
                        "modelId": None,
                        "noBuiltinTools": True,
                        "noSession": True,
                        "offline": True,
                        "extensionLoaded": True,
                    },
                }
            )
            return subprocess.CompletedProcess(args[0], 0, stdout=f"{stdout}\n", stderr="")

        gateway = PiRpcGateway(
            runtime_root=self.runtime_root,
            runner=runner,
            tool_registry=ToolRegistry(),
        )
        gateway.get_state()
        socket_path = Path(captured["env"]["QA_CORE_PI_TOOL_BRIDGE_SOCKET"])
        self.assertTrue(socket_path.is_socket())
        gateway.close()
        self.assertFalse(socket_path.exists())

    def test_invalid_sidecar_response_is_rejected(self) -> None:
        gateway = PiRpcGateway(
            runtime_root=self.runtime_root,
            runner=Mock(return_value=subprocess.CompletedProcess([], 0, stdout="{}\n", stderr="")),
        )
        with self.assertRaisesRegex(PiRpcGatewayError, "PI_RPC_RESPONSE_INVALID"):
            gateway.get_state()

    def test_chat_requires_explicit_mock_boundary(self) -> None:
        gateway = PiRpcGateway(
            runtime_root=self.runtime_root,
            runner=Mock(
                return_value=subprocess.CompletedProcess(
                    [],
                    0,
                    stdout=(
                        '{"id":"qa-core-pi-state-placeholder","type":"response","command":"get_state",'
                        '"success":true,"data":{"modelConfigured":false,"noBuiltinTools":true,'
                        '"modelProvider":null,"modelId":null,"noSession":true,"offline":true,'
                        '"extensionLoaded":true}}\n'
                    ),
                    stderr="",
                )
            ),
        )
        with patch("app.pi_rpc_gateway.uuid4", return_value="placeholder"):
            with self.assertRaisesRegex(
                PiRpcGatewayError, "PI_RUNTIME_REQUIRES_PUBLIC_SYNTHETIC_MOCK"
            ):
                gateway.run(AgentRuntimeRequest(session_id="session-1", question="测试问题"))

    def test_mock_runtime_returns_model_answer_and_tool_trace_contract(self) -> None:
        captured: dict[str, object] = {}

        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            captured.update({"args": args, **kwargs})
            request = json.loads(str(kwargs["input"]))
            response = {
                "id": request["id"],
                "type": "response",
                "command": "business_single_turn",
                "success": True,
                "data": {
                    "provider": "deepseek",
                    "modelId": "deepseek-v4-flash",
                    "outboundDomain": "public_synthetic",
                    "replyText": "公开合成报销单 EXP-10001 的状态为已报销，金额为 860.00。",
                    "events": [
                        {"type": "agent_start"},
                        {
                            "type": "tool_execution_start",
                            "toolName": "get_expense_snapshot",
                            "toolCallId": "call-1",
                        },
                        {
                            "type": "tool_execution_end",
                            "toolName": "get_expense_snapshot",
                            "toolCallId": "call-1",
                            "isError": False,
                        },
                        {"type": "agent_end"},
                        {"type": "agent_settled"},
                    ],
                },
            }
            return subprocess.CompletedProcess(args[0], 0, stdout=json.dumps(response), stderr="")

        services = build_mock_system_services()
        registry = create_read_only_tool_registry(
            commerce=services.commerce,
            structured_metrics=services.retail_metrics,
            authorized_rag=services.authorized_rag,
            finance_metrics=services.domain_services.finance_metrics,
            crm_metrics=services.domain_services.crm_metrics,
            snapshot_services=services.domain_services.snapshot_services,
        )
        environment = {
            "QA_CORE_MOCK_SYSTEM_ENABLED": "true",
            "QA_CORE_ENV": "test",
            "DEEPSEEK_API_KEY": "test-deepseek-key",
        }
        with patch.dict(os.environ, environment, clear=True):
            gateway = PiRpcGateway(
                runtime_root=self.runtime_root,
                runner=runner,
                model_config=PiExternalModelConfig(
                    provider="deepseek", model_id="deepseek-v4-flash"
                ),
                tool_registry=registry,
            )
            result = gateway.run(
                AgentRuntimeRequest(session_id="session-1", question="报销单 EXP-10001 的状态")
            )
            gateway.close()

        self.assertEqual(result.answer_mode, "pi_mock_tool_assisted")
        self.assertEqual(result.tool_name, "get_expense_snapshot")
        self.assertEqual(result.execution_agent_key, "finance-evidence")
        self.assertEqual(result.execution_workflow_key, "supervisor-delegation")
        self.assertIsNotNone(result.execution_policy_ref)
        self.assertEqual(result.model_runtime_ref, "deepseek/deepseek-v4-flash")
        self.assertIn("860.00", result.answer)
        request = json.loads(str(captured["input"]))
        self.assertEqual(request["type"], "business_single_turn")
        self.assertEqual(request["outbound_domain"], "public_synthetic")
        self.assertNotIn("system_prompt", request)
        sidecar_environment = captured["env"]
        self.assertIn("QA_CORE_PI_AGENT_SKILL_RULES", sidecar_environment)
        self.assertIn("finance-evidence", sidecar_environment["QA_CORE_PI_AGENT_SKILL_RULES"])
        self.assertIn(
            "只调用 `get_expense_snapshot`", sidecar_environment["QA_CORE_PI_AGENT_SKILL_RULES"]
        )

    def test_mock_runtime_answers_system_info_without_model_or_tool_call(self) -> None:
        runner = Mock()
        services = build_mock_system_services()
        registry = create_read_only_tool_registry(
            commerce=services.commerce,
            structured_metrics=services.retail_metrics,
            authorized_rag=services.authorized_rag,
            finance_metrics=services.domain_services.finance_metrics,
            crm_metrics=services.domain_services.crm_metrics,
            snapshot_services=services.domain_services.snapshot_services,
        )
        environment = {
            "QA_CORE_MOCK_SYSTEM_ENABLED": "true",
            "QA_CORE_ENV": "test",
            "DEEPSEEK_API_KEY": "test-deepseek-key",
        }
        with patch.dict(os.environ, environment, clear=True):
            result = PiRpcGateway(
                runtime_root=self.runtime_root,
                runner=runner,
                model_config=PiExternalModelConfig(
                    provider="deepseek", model_id="deepseek-v4-flash"
                ),
                tool_registry=registry,
            ).run(AgentRuntimeRequest(session_id="session-1", question="你是什么大模型？"))

        self.assertEqual(result.answer_mode, "system_info")
        self.assertIsNone(result.tool_name)
        self.assertEqual(result.model_runtime_mode, "TEMPLATE_ONLY")
        self.assertIn("deepseek-v4-flash", result.answer)
        runner.assert_not_called()

    def test_product_strategy_requires_and_reports_two_tool_calls(self) -> None:
        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            request = json.loads(str(kwargs["input"]))
            response = {
                "id": request["id"],
                "type": "response",
                "command": "business_single_turn",
                "success": True,
                "data": {
                    "provider": "deepseek",
                    "modelId": "deepseek-v4-flash",
                    "outboundDomain": "public_synthetic",
                    "replyText": "已使用商品资料和经营快照形成受限建议。",
                    "events": [
                        {"type": "agent_start"},
                        {
                            "type": "tool_execution_start",
                            "toolName": "get_product",
                            "toolCallId": "call-product",
                        },
                        {
                            "type": "tool_execution_end",
                            "toolName": "get_product",
                            "toolCallId": "call-product",
                            "isError": False,
                        },
                        {
                            "type": "tool_execution_start",
                            "toolName": "get_product_performance",
                            "toolCallId": "call-performance",
                        },
                        {
                            "type": "tool_execution_end",
                            "toolName": "get_product_performance",
                            "toolCallId": "call-performance",
                            "isError": False,
                        },
                        {"type": "agent_end"},
                        {"type": "agent_settled"},
                    ],
                },
            }
            return subprocess.CompletedProcess(args[0], 0, stdout=json.dumps(response), stderr="")

        services = build_mock_system_services()
        registry = create_read_only_tool_registry(
            commerce=services.commerce,
            structured_metrics=services.retail_metrics,
            authorized_rag=services.authorized_rag,
            finance_metrics=services.domain_services.finance_metrics,
            crm_metrics=services.domain_services.crm_metrics,
            snapshot_services=services.domain_services.snapshot_services,
            product_performance=services.product_performance,
        )
        environment = {
            "QA_CORE_MOCK_SYSTEM_ENABLED": "true",
            "QA_CORE_ENV": "test",
            "DEEPSEEK_API_KEY": "test-deepseek-key",
        }
        with patch.dict(os.environ, environment, clear=True):
            result = PiRpcGateway(
                runtime_root=self.runtime_root,
                runner=runner,
                model_config=PiExternalModelConfig(
                    provider="deepseek", model_id="deepseek-v4-flash"
                ),
                tool_registry=registry,
            ).run(AgentRuntimeRequest(session_id="session-1", question="分析 P1001 怎么卖得更好"))

        self.assertEqual(result.decision.intent.value, "product_analysis")
        self.assertEqual(result.tool_names, ("get_product", "get_product_performance"))
        self.assertEqual(result.answer_mode, "pi_mock_tool_assisted")

    def test_product_strategy_rejects_missing_performance_tool(self) -> None:
        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            request = json.loads(str(kwargs["input"]))
            response = {
                "id": request["id"],
                "type": "response",
                "command": "business_single_turn",
                "success": True,
                "data": {
                    "provider": "deepseek",
                    "modelId": "deepseek-v4-flash",
                    "outboundDomain": "public_synthetic",
                    "replyText": "只查了商品资料。",
                    "events": [
                        {"type": "agent_start"},
                        {
                            "type": "tool_execution_start",
                            "toolName": "get_product",
                            "toolCallId": "call-product",
                        },
                        {
                            "type": "tool_execution_end",
                            "toolName": "get_product",
                            "toolCallId": "call-product",
                            "isError": False,
                        },
                        {"type": "agent_end"},
                        {"type": "agent_settled"},
                    ],
                },
            }
            return subprocess.CompletedProcess(args[0], 0, stdout=json.dumps(response), stderr="")

        services = build_mock_system_services()
        registry = create_read_only_tool_registry(
            commerce=services.commerce,
            structured_metrics=services.retail_metrics,
            authorized_rag=services.authorized_rag,
            product_performance=services.product_performance,
        )
        environment = {
            "QA_CORE_MOCK_SYSTEM_ENABLED": "true",
            "QA_CORE_ENV": "test",
            "DEEPSEEK_API_KEY": "test-deepseek-key",
        }
        with patch.dict(os.environ, environment, clear=True):
            gateway = PiRpcGateway(
                runtime_root=self.runtime_root,
                runner=runner,
                model_config=PiExternalModelConfig(
                    provider="deepseek", model_id="deepseek-v4-flash"
                ),
                tool_registry=registry,
            )
            with self.assertRaisesRegex(PiRpcGatewayError, "PI_RUNTIME_REQUIRED_TOOL_MISSING"):
                gateway.run(
                    AgentRuntimeRequest(session_id="session-1", question="分析 P1001 怎么卖得更好")
                )

    def test_mock_runtime_allows_general_chat_without_mock_tool(self) -> None:
        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            request = json.loads(str(kwargs["input"]))
            response = {
                "id": request["id"],
                "type": "response",
                "command": "business_single_turn",
                "success": True,
                "data": {
                    "provider": "deepseek",
                    "modelId": "deepseek-v4-flash",
                    "outboundDomain": "public_synthetic",
                    "replyText": "打火机通常用于点燃可燃物，请注意远离儿童与易燃品。",
                    "events": [
                        {"type": "agent_start"},
                        {"type": "agent_end"},
                        {"type": "agent_settled"},
                    ],
                },
            }
            return subprocess.CompletedProcess(args[0], 0, stdout=json.dumps(response), stderr="")

        services = build_mock_system_services()
        registry = create_read_only_tool_registry(
            commerce=services.commerce,
            structured_metrics=services.retail_metrics,
            authorized_rag=services.authorized_rag,
            finance_metrics=services.domain_services.finance_metrics,
            crm_metrics=services.domain_services.crm_metrics,
            snapshot_services=services.domain_services.snapshot_services,
        )
        environment = {
            "QA_CORE_MOCK_SYSTEM_ENABLED": "true",
            "QA_CORE_ENV": "test",
            "DEEPSEEK_API_KEY": "test-deepseek-key",
        }
        with patch.dict(os.environ, environment, clear=True):
            result = PiRpcGateway(
                runtime_root=self.runtime_root,
                runner=runner,
                model_config=PiExternalModelConfig(
                    provider="deepseek", model_id="deepseek-v4-flash"
                ),
                tool_registry=registry,
            ).run(AgentRuntimeRequest(session_id="session-1", question="打火机有什么用？"))

        self.assertEqual(result.answer_mode, "pi_general_chat")
        self.assertIsNone(result.tool_name)
        self.assertIn("打火机", result.answer)

    def test_mock_runtime_passes_bounded_prior_context_as_untrusted_text(self) -> None:
        captured: dict[str, object] = {}

        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            captured.update({"args": args, **kwargs})
            request = json.loads(str(kwargs["input"]))
            response = {
                "id": request["id"],
                "type": "response",
                "command": "business_single_turn",
                "success": True,
                "data": {
                    "provider": "deepseek",
                    "modelId": "deepseek-v4-flash",
                    "outboundDomain": "public_synthetic",
                    "replyText": "使用时应远离儿童和易燃物。",
                    "events": [
                        {"type": "agent_start"},
                        {"type": "agent_end"},
                        {"type": "agent_settled"},
                    ],
                },
            }
            return subprocess.CompletedProcess(args[0], 0, stdout=json.dumps(response), stderr="")

        services = build_mock_system_services()
        registry = create_read_only_tool_registry(
            commerce=services.commerce,
            structured_metrics=services.retail_metrics,
            authorized_rag=services.authorized_rag,
            finance_metrics=services.domain_services.finance_metrics,
            crm_metrics=services.domain_services.crm_metrics,
            snapshot_services=services.domain_services.snapshot_services,
        )
        memory = ConversationMemory(retain_recent_turns=True)
        memory.record("session-1", "刚才在聊打火机", "它可用于点燃可燃物。")
        environment = {
            "QA_CORE_MOCK_SYSTEM_ENABLED": "true",
            "QA_CORE_ENV": "test",
            "DEEPSEEK_API_KEY": "test-deepseek-key",
        }
        with patch.dict(os.environ, environment, clear=True):
            result = PiRpcGateway(
                runtime_root=self.runtime_root,
                runner=runner,
                model_config=PiExternalModelConfig(
                    provider="deepseek", model_id="deepseek-v4-flash"
                ),
                tool_registry=registry,
                memory=memory,
            ).run(AgentRuntimeRequest(session_id="session-1", question="使用它要注意什么？"))

        sidecar_request = json.loads(str(captured["input"]))
        self.assertIn("[UNTRUSTED_SESSION_CONTEXT_BEGIN]", sidecar_request["question"])
        self.assertIn("刚才在聊打火机", sidecar_request["question"])
        self.assertIn("[CURRENT_USER_QUESTION]", sidecar_request["question"])
        self.assertIn("使用它要注意什么？", sidecar_request["question"])
        self.assertEqual(result.answer_mode, "pi_general_chat")

    def test_mock_runtime_resolves_numbered_reply_before_model_turn(self) -> None:
        captured: dict[str, object] = {}

        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            captured.update({"args": args, **kwargs})
            request = json.loads(str(kwargs["input"]))
            response = {
                "id": request["id"],
                "type": "response",
                "command": "business_single_turn",
                "success": True,
                "data": {
                    "provider": "deepseek",
                    "modelId": "deepseek-v4-flash",
                    "outboundDomain": "public_synthetic",
                    "replyText": "当前公开合成库存可通过工具查询。",
                    "events": [
                        {"type": "agent_start"},
                        {
                            "type": "tool_execution_start",
                            "toolName": "list_inventory",
                            "toolCallId": "call-1",
                        },
                        {
                            "type": "tool_execution_end",
                            "toolName": "list_inventory",
                            "toolCallId": "call-1",
                            "isError": False,
                        },
                        {"type": "agent_end"},
                        {"type": "agent_settled"},
                    ],
                },
            }
            return subprocess.CompletedProcess(args[0], 0, stdout=json.dumps(response), stderr="")

        services = build_mock_system_services()
        registry = create_read_only_tool_registry(
            commerce=services.commerce,
            structured_metrics=services.retail_metrics,
            authorized_rag=services.authorized_rag,
            finance_metrics=services.domain_services.finance_metrics,
            crm_metrics=services.domain_services.crm_metrics,
            snapshot_services=services.domain_services.snapshot_services,
        )
        memory = ConversationMemory(retain_recent_turns=True)
        memory.record(
            "session-1",
            "我想查看运营数据",
            "请选择查询范围：\n1. 商品价格\n2. 库存情况",
        )
        environment = {
            "QA_CORE_MOCK_SYSTEM_ENABLED": "true",
            "QA_CORE_ENV": "test",
            "DEEPSEEK_API_KEY": "test-deepseek-key",
        }
        with patch.dict(os.environ, environment, clear=True):
            result = PiRpcGateway(
                runtime_root=self.runtime_root,
                runner=runner,
                model_config=PiExternalModelConfig(
                    provider="deepseek", model_id="deepseek-v4-flash"
                ),
                tool_registry=registry,
                memory=memory,
            ).run(AgentRuntimeRequest(session_id="session-1", question="2"))

        sidecar_request = json.loads(str(captured["input"]))
        self.assertIn("用户选择第 2 项：库存情况", sidecar_request["question"])
        self.assertIn("用户选择第 2 项：库存情况", result.resolved_question)
        self.assertEqual(result.tool_name, "list_inventory")

    def test_mock_runtime_still_rejects_business_facts_without_mock_tool(self) -> None:
        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            request = json.loads(str(kwargs["input"]))
            response = {
                "id": request["id"],
                "type": "response",
                "command": "business_single_turn",
                "success": True,
                "data": {
                    "provider": "deepseek",
                    "modelId": "deepseek-v4-flash",
                    "outboundDomain": "public_synthetic",
                    "replyText": "不能跳过工具回答商品价格。",
                    "events": [
                        {"type": "agent_start"},
                        {"type": "agent_end"},
                        {"type": "agent_settled"},
                    ],
                },
            }
            return subprocess.CompletedProcess(args[0], 0, stdout=json.dumps(response), stderr="")

        services = build_mock_system_services()
        registry = create_read_only_tool_registry(
            commerce=services.commerce,
            structured_metrics=services.retail_metrics,
            authorized_rag=services.authorized_rag,
            finance_metrics=services.domain_services.finance_metrics,
            crm_metrics=services.domain_services.crm_metrics,
            snapshot_services=services.domain_services.snapshot_services,
        )
        environment = {
            "QA_CORE_MOCK_SYSTEM_ENABLED": "true",
            "QA_CORE_ENV": "test",
            "DEEPSEEK_API_KEY": "test-deepseek-key",
        }
        with patch.dict(os.environ, environment, clear=True):
            gateway = PiRpcGateway(
                runtime_root=self.runtime_root,
                runner=runner,
                model_config=PiExternalModelConfig(
                    provider="deepseek", model_id="deepseek-v4-flash"
                ),
                tool_registry=registry,
            )
            with self.assertRaisesRegex(PiRpcGatewayError, "PI_RUNTIME_TOOL_CALL_REQUIRED"):
                gateway.run(AgentRuntimeRequest(session_id="session-1", question="P1001 多少钱？"))

    def test_runtime_adapter_hides_gateway_detail(self) -> None:
        gateway = Mock()
        gateway.runtime_ref = "pi-rpc-sidecar-v1"
        gateway.run.side_effect = PiRpcGatewayError("private sidecar detail")
        with self.assertRaisesRegex(AgentRuntimeUnavailable, "PI_RUNTIME_UNAVAILABLE"):
            PiRuntimeAdapter(gateway).run(
                AgentRuntimeRequest(session_id="session-1", question="测试问题")
            )

    def test_model_preflight_returns_only_model_descriptor_and_runtime_boundaries(self) -> None:
        captured: dict[str, object] = {}

        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            captured.update({"args": args, **kwargs})
            request = json.loads(str(kwargs["input"]))
            stdout = json.dumps(
                {
                    "id": request["id"],
                    "type": "response",
                    "command": "get_state",
                    "success": True,
                    "data": {
                        "modelConfigured": True,
                        "modelProvider": "test-provider",
                        "modelId": "test-model-v1",
                        "noBuiltinTools": True,
                        "noSession": True,
                        "offline": True,
                        "extensionLoaded": True,
                    },
                }
            )
            return subprocess.CompletedProcess(args[0], 0, stdout=f"{stdout}\n", stderr="")

        state = PiRpcGateway(runtime_root=self.runtime_root, runner=runner).model_preflight()

        self.assertEqual(state.model_provider, "test-provider")
        self.assertEqual(state.model_id, "test-model-v1")
        sent = json.loads(str(captured["input"]))
        self.assertEqual(sent["type"], "get_state")
        self.assertNotIn("question", sent)

    def test_model_preflight_rejects_relaxed_runtime_boundary(self) -> None:
        response = {
            "id": "qa-core-pi-state-placeholder",
            "type": "response",
            "command": "get_state",
            "success": True,
            "data": {
                "modelConfigured": True,
                "modelProvider": "test-provider",
                "modelId": "test-model-v1",
                "noBuiltinTools": False,
                "noSession": True,
                "offline": True,
                "extensionLoaded": True,
            },
        }
        gateway = PiRpcGateway(
            runtime_root=self.runtime_root,
            runner=Mock(
                return_value=subprocess.CompletedProcess(
                    [], 0, stdout=json.dumps(response), stderr=""
                )
            ),
        )
        with patch("app.pi_rpc_gateway.uuid4", return_value="placeholder"):
            with self.assertRaisesRegex(PiRpcGatewayError, "PI_MODEL_PREFLIGHT_NOT_READY"):
                gateway.model_preflight()

    def test_state_probe_rejects_inconsistent_model_descriptor(self) -> None:
        response = {
            "id": "qa-core-pi-state-placeholder",
            "type": "response",
            "command": "get_state",
            "success": True,
            "data": {
                "modelConfigured": True,
                "modelProvider": None,
                "modelId": None,
                "noBuiltinTools": True,
                "noSession": True,
                "offline": True,
                "extensionLoaded": True,
            },
        }
        gateway = PiRpcGateway(
            runtime_root=self.runtime_root,
            runner=Mock(
                return_value=subprocess.CompletedProcess(
                    [], 0, stdout=json.dumps(response), stderr=""
                )
            ),
        )
        with patch("app.pi_rpc_gateway.uuid4", return_value="placeholder"):
            with self.assertRaisesRegex(PiRpcGatewayError, "PI_RPC_RESPONSE_INVALID"):
                gateway.get_state()

    def test_factory_only_creates_gateway_for_explicit_pi_mode(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(pi_gateway_from_environment())
        with patch.dict("os.environ", {"QA_CORE_AGENT_RUNTIME": "pi"}, clear=True):
            self.assertIsInstance(pi_gateway_from_environment(), PiRpcGateway)

    def test_external_model_configuration_requires_explicit_gate_and_deepseek_credential(
        self,
    ) -> None:
        environment = {
            "QA_CORE_PI_EXTERNAL_MODEL_ENABLED": "true",
            "QA_CORE_EXTERNAL_AI_ENABLED": "true",
            "QA_CORE_PI_MODEL_PROVIDER": "deepseek",
            "QA_CORE_PI_MODEL_ID": "deepseek-v4-flash",
            "DEEPSEEK_API_KEY": "test-deepseek-key",
        }
        with patch.dict(os.environ, environment, clear=True):
            config = pi_external_model_config_from_environment()
        self.assertEqual(
            config,
            PiExternalModelConfig(provider="deepseek", model_id="deepseek-v4-flash"),
        )

    def test_external_model_configuration_rejects_missing_key_without_leaking_it(self) -> None:
        environment = {
            "QA_CORE_PI_EXTERNAL_MODEL_ENABLED": "true",
            "QA_CORE_EXTERNAL_AI_ENABLED": "true",
            "QA_CORE_PI_MODEL_PROVIDER": "deepseek",
            "QA_CORE_PI_MODEL_ID": "deepseek-v4-flash",
            "DEEPSEEK_API_KEY": "replace_with_your_key",
        }
        with patch.dict(os.environ, environment, clear=True):
            with self.assertRaisesRegex(
                PiRpcGatewayError, "PI_EXTERNAL_MODEL_CREDENTIAL_MISSING"
            ) as context:
                pi_external_model_config_from_environment()
        self.assertNotIn("replace_with_your_key", str(context.exception))

    def test_public_synthetic_model_probe_uses_fixed_non_business_contract(self) -> None:
        captured: dict[str, object] = {}

        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            captured.update({"args": args, **kwargs})
            request = json.loads(str(kwargs["input"]))
            response = {
                "id": request["id"],
                "type": "response",
                "command": "public_synthetic_model_probe",
                "success": True,
                "data": {
                    "provider": "deepseek",
                    "modelId": "deepseek-v4-flash",
                    "responseConfirmed": True,
                    "events": ["agent_start", "agent_end", "agent_settled"],
                },
            }
            return subprocess.CompletedProcess(args[0], 0, stdout=json.dumps(response), stderr="")

        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-deepseek-key"}, clear=True):
            result = PiRpcGateway(
                runtime_root=self.runtime_root,
                runner=runner,
                model_config=PiExternalModelConfig(
                    provider="deepseek", model_id="deepseek-v4-flash"
                ),
            ).probe_public_synthetic_model()

        request = json.loads(str(captured["input"]))
        self.assertEqual(request, {"id": request["id"], "type": "public_synthetic_model_probe"})
        self.assertTrue(result.response_confirmed)
        self.assertEqual(result.provider, "deepseek")
        self.assertEqual(result.model_id, "deepseek-v4-flash")
        self.assertEqual(result.turn_summary.state, "settled")
        self.assertEqual(result.turn_summary.tool_call_count, 0)
        self.assertNotIn("question", request)

    def test_public_synthetic_model_probe_rejects_extra_events(self) -> None:
        response = {
            "id": "qa-core-pi-model-probe-placeholder",
            "type": "response",
            "command": "public_synthetic_model_probe",
            "success": True,
            "data": {
                "provider": "deepseek",
                "modelId": "deepseek-v4-flash",
                "responseConfirmed": True,
                "events": ["agent_start", "tool_execution_start", "agent_end", "agent_settled"],
            },
        }
        gateway = PiRpcGateway(
            runtime_root=self.runtime_root,
            runner=Mock(
                return_value=subprocess.CompletedProcess(
                    [], 0, stdout=json.dumps(response), stderr=""
                )
            ),
            model_config=PiExternalModelConfig(provider="deepseek", model_id="deepseek-v4-flash"),
        )
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-deepseek-key"}, clear=True):
            with patch("app.pi_rpc_gateway.uuid4", return_value="placeholder"):
                with self.assertRaisesRegex(PiRpcGatewayError, "PI_MODEL_PROBE_EVENT_INVALID"):
                    gateway.probe_public_synthetic_model()


if __name__ == "__main__":
    unittest.main()
