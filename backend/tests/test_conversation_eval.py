# =============================================================================
# QA Core 模块说明：backend/tests/test_conversation_eval.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""主 Agent 意图识别与会话承接的公开合成回归。"""

from __future__ import annotations

import unittest

from app.conversation_eval import (
    CONTEXT_CASES,
    CONTRACT_VERSION,
    INTENT_CASES,
    assert_contract_cases,
    evaluate_context_cases,
    evaluate_intent_cases,
)


class ConversationEvalTests(unittest.TestCase):
    def test_contract_covers_normal_boundary_and_contextual_paths(self) -> None:
        assert_contract_cases()
        self.assertEqual(CONTRACT_VERSION, "conversation-intent-context-synthetic-v1")
        self.assertGreaterEqual(len(INTENT_CASES), 40)
        self.assertGreaterEqual(len(CONTEXT_CASES), 4)

    def test_all_fixed_intent_cases_keep_expected_intent_and_reason(self) -> None:
        for case, actual_intent, actual_reason in evaluate_intent_cases():
            with self.subTest(question=case.question):
                self.assertEqual(actual_intent, case.expected_intent)
                self.assertEqual(actual_reason, case.expected_reason_code)

    def test_context_cases_keep_reference_and_trigger_expected_tool_route(self) -> None:
        for case, resolved, actual_intent in evaluate_context_cases():
            with self.subTest(followup=case.followup):
                self.assertIn(case.expected_reference, resolved)
                self.assertEqual(actual_intent, case.expected_intent)


if __name__ == "__main__":
    unittest.main()
