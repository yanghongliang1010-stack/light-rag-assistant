# =============================================================================
# QA Core 模块说明：backend/tests/test_pi_turn_trace.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Pi 单轮事件聚合的正常、关联和日志边界回归。"""

from __future__ import annotations

import unittest
from unittest.mock import patch

from app.pi_turn_trace import PiTurnTrace, PiTurnTraceError


class PiTurnTraceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.trace = PiTurnTrace(
            allowed_tool_names=frozenset(
                {
                    "query_metric",
                    "search_authorized_knowledge",
                    "get_product",
                    "get_order_snapshot",
                }
            )
        )

    def test_trace_associates_allowlisted_tool_events_without_result_payload(self) -> None:
        self.trace.consume({"type": "agent_start"})
        self.trace.consume(
            {
                "type": "tool_execution_start",
                "toolCallId": "call-1",
                "toolName": "get_product",
                "args": {"product_id": "P1001"},
            }
        )
        self.trace.consume(
            {
                "type": "tool_execution_end",
                "toolCallId": "call-1",
                "toolName": "get_product",
                "isError": False,
                "result": {"content": "not retained"},
            }
        )
        self.trace.consume({"type": "agent_end", "messages": ["not retained"]})
        self.trace.consume({"type": "agent_settled"})

        summary = self.trace.summary()
        self.assertEqual(summary.state, "settled")
        self.assertEqual(summary.tool_call_count, 1)
        self.assertEqual(summary.tool_result_count, 1)
        self.assertEqual(summary.failed_tool_count, 0)
        self.assertEqual(summary.tool_names, ("get_product",))
        self.assertNotIn("P1001", repr(summary))
        self.assertNotIn("not retained", repr(summary))

    def test_trace_rejects_unknown_tool_and_mismatched_result(self) -> None:
        self.trace.consume({"type": "agent_start"})
        with self.assertRaisesRegex(PiTurnTraceError, "PI_TURN_TOOL_NOT_ALLOWED"):
            self.trace.consume(
                {
                    "type": "tool_execution_start",
                    "toolCallId": "call-unknown",
                    "toolName": "bash",
                }
            )
        self.trace.consume(
            {
                "type": "tool_execution_start",
                "toolCallId": "call-2",
                "toolName": "get_product",
            }
        )
        with self.assertRaisesRegex(PiTurnTraceError, "PI_TURN_TOOL_ASSOCIATION_INVALID"):
            self.trace.consume(
                {
                    "type": "tool_execution_end",
                    "toolCallId": "call-2",
                    "toolName": "get_order_snapshot",
                    "isError": False,
                }
            )

    def test_trace_logs_only_safe_event_metadata(self) -> None:
        with patch("app.pi_turn_trace.log_event") as log_event:
            self.trace.consume({"type": "agent_start"})
            self.trace.consume(
                {
                    "type": "tool_execution_start",
                    "toolCallId": "call-3",
                    "toolName": "get_product",
                    "args": {"product_id": "P1001"},
                }
            )
            self.trace.consume(
                {
                    "type": "tool_execution_end",
                    "toolCallId": "call-3",
                    "toolName": "get_product",
                    "isError": True,
                    "result": {"private": "not logged"},
                }
            )

        for call in log_event.call_args_list:
            kwargs = call.kwargs
            self.assertNotIn("args", kwargs)
            self.assertNotIn("result", kwargs)
            self.assertNotIn("toolCallId", kwargs)
        self.assertEqual(log_event.call_count, 3)


if __name__ == "__main__":
    unittest.main()
