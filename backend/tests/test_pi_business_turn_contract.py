# =============================================================================
# QA Core 模块说明：backend/tests/test_pi_business_turn_contract.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""受控业务单轮回合 sidecar 与 Python 回合门禁的公开合成合同。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.pi_rpc_gateway import (
    PiBusinessTurnSummary,
    PiExternalModelConfig,
    PiRpcGateway,
    PiRpcGatewayError,
)
from app.tool_registry import ProductToolInput, ToolDefinition, ToolRegistry


class PiBusinessTurnSidecarContractTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(__file__).resolve().parents[1]
        self.script = (root / "pi-runtime" / "scripts" / "rpc-business-turn-gateway.mjs").read_text(
            encoding="utf-8"
        )

    def test_sidecar_accepts_only_approved_domains_and_a_fixed_question(self) -> None:
        self.assertIn('request.type !== "business_single_turn"', self.script)
        self.assertIn('"public_synthetic"', self.script)
        self.assertIn('"uci"', self.script)
        self.assertIn('typeof request.outbound_domain !== "string"', self.script)
        self.assertIn("request.question.length > 1000", self.script)

    def test_sidecar_forbids_caller_supplied_prompts_tools_or_extra_fields(self) -> None:
        self.assertIn('"--no-builtin-tools"', self.script)
        self.assertIn('"--extension"', self.script)
        self.assertNotIn("request.system_prompt", self.script)
        self.assertNotIn("request.tools", self.script)
        self.assertNotIn("request.allowed_tools", self.script)

    def test_sidecar_carries_model_and_bridge_environment_only(self) -> None:
        self.assertIn("DEEPSEEK_API_KEY: process.env.DEEPSEEK_API_KEY", self.script)
        self.assertIn("QA_CORE_PI_TOOL_BRIDGE_SOCKET", self.script)
        self.assertNotIn("PI_OFFLINE", self.script)

    def test_sidecar_prompt_forbids_claiming_units_or_currency(self) -> None:
        self.assertIn("不得声称单位、币种", self.script)
        self.assertIn("无法从工具结果确认的信息一律不要写", self.script)
        self.assertIn("通用常识、日常解释、闲聊", self.script)
        self.assertIn("不得把回答表述为来自业务系统", self.script)


class PiBusinessTurnGatewayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp(prefix="qa-core-pi-business-turn-"))
        runtime_root = self.directory
        (runtime_root / "scripts").mkdir()
        (runtime_root / "scripts" / "rpc-business-turn-gateway.mjs").write_text(
            "// test", encoding="utf-8"
        )
        self.runtime_root = runtime_root
        registry = ToolRegistry()
        registry.register(
            ToolDefinition(
                name="get_product",
                description="按商品编号读取商品名称、价格、库存和状态。",
                input_model=ProductToolInput,
                handler=lambda arguments, context: {"success": True},
            )
        )
        self.registry = registry
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)

    def _gateway(self, runner=None) -> PiRpcGateway:
        return PiRpcGateway(
            runtime_root=self.runtime_root,
            runner=runner
            or self._echo_runner(self._default_events(), "商品名称与库存以工具返回为准。"),
            model_config=PiExternalModelConfig(provider="deepseek", model_id="deepseek-v4-flash"),
            tool_registry=self.registry,
        )

    @staticmethod
    def _default_events() -> list[dict]:
        return [
            {"type": "agent_start"},
            {"type": "tool_execution_start", "toolName": "get_product", "toolCallId": "call-1"},
            {"type": "tool_execution_end", "toolName": "get_product", "toolCallId": "call-1"},
            {"type": "agent_end"},
            {"type": "agent_settled"},
        ]

    def _echo_runner(self, events: list[dict], reply_text: str):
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
                    "outboundDomain": "uci",
                    "events": events,
                    "replyText": reply_text,
                },
            }
            return subprocess.CompletedProcess(args[0], 0, stdout=json.dumps(response), stderr="")

        runner.captured = captured  # type: ignore[attr-defined]
        return runner

    def test_business_turn_accepts_approved_domain_and_tracks_tool_events(self) -> None:
        runner = self._echo_runner(self._default_events(), "商品名称与库存以工具返回为准。")
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-deepseek-key"}, clear=True):
            result = self._gateway(runner).run_business_turn(
                question="P1001 的商品价格是多少？",
                outbound_domain="uci",
            )
        self.assertIsInstance(result, PiBusinessTurnSummary)
        self.assertEqual(result.outbound_domain, "uci")
        self.assertEqual(result.reply_text, "商品名称与库存以工具返回为准。")
        self.assertEqual(result.turn_summary.state, "settled")
        self.assertEqual(result.turn_summary.tool_call_count, 1)
        self.assertEqual(result.turn_summary.tool_names, ("get_product",))
        request = json.loads(str(runner.captured["input"]))  # type: ignore[attr-defined]
        self.assertEqual(
            request,
            {
                "id": request["id"],
                "type": "business_single_turn",
                "outbound_domain": "uci",
                "question": "P1001 的商品价格是多少？",
            },
        )
        self.assertNotIn("system_prompt", request)
        self.assertNotIn("tools", request)

    def test_business_turn_rejects_domains_outside_the_approved_set(self) -> None:
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-deepseek-key"}, clear=True):
            with self.assertRaisesRegex(PiRpcGatewayError, "PI_TURN_OUTBOUND_DOMAIN_NOT_ALLOWED"):
                self._gateway().run_business_turn(
                    question="DataCo 域问题", outbound_domain="dataco"
                )

    def test_business_turn_rejects_events_for_unregistered_tools(self) -> None:
        events = [
            {"type": "agent_start"},
            {"type": "tool_execution_start", "toolName": "query_metric", "toolCallId": "call-9"},
            {"type": "tool_execution_end", "toolName": "query_metric", "toolCallId": "call-9"},
            {"type": "agent_end"},
            {"type": "agent_settled"},
        ]
        runner = self._echo_runner(events, "不应出现未注册工具。")
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-deepseek-key"}, clear=True):
            with self.assertRaisesRegex(PiRpcGatewayError, "PI_BUSINESS_TURN_EVENT_INVALID"):
                self._gateway(runner).run_business_turn(question="指标对比", outbound_domain="uci")

    def test_business_turn_rejects_empty_reply(self) -> None:
        runner = self._echo_runner(
            [
                {"type": "agent_start"},
                {"type": "agent_end"},
                {"type": "agent_settled"},
            ],
            "   ",
        )
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-deepseek-key"}, clear=True):
            with self.assertRaisesRegex(PiRpcGatewayError, "PI_RPC_RESPONSE_INVALID"):
                self._gateway(runner).run_business_turn(
                    question="无回答回合", outbound_domain="uci"
                )


if __name__ == "__main__":
    unittest.main()
