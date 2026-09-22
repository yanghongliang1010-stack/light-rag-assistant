# =============================================================================
# QA Core 模块说明：backend/tests/test_evidence_boundary.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""公开合成场景下的追问与拒答边界。"""

from __future__ import annotations

import unittest

from app.evidence_boundary import (
    clarification_boundary,
    mixed_error_boundary,
    unavailable_boundary,
)


class EvidenceBoundaryTests(unittest.TestCase):
    def test_missing_scope_asks_only_for_the_minimum_required_input(self) -> None:
        result = clarification_boundary("MISSING_QUERY_SCOPE")

        self.assertEqual(result.answer_mode, "clarify_required")
        self.assertEqual(result.reason_code, "MISSING_QUERY_SCOPE")
        self.assertIn("业务日期", result.answer)

    def test_missing_inventory_is_refused_without_a_guess(self) -> None:
        result = unavailable_boundary("MISSING_INVENTORY_SNAPSHOT")

        self.assertEqual(result.answer_mode, "evidence_unavailable")
        self.assertIn("不能由商品资料或订单明细推测", result.answer)

    def test_mixed_missing_rag_evidence_is_refused_not_sent_to_a_model(self) -> None:
        result = mixed_error_boundary("RAG_EVIDENCE_EMPTY")

        self.assertEqual(result.reason_code, "NO_RELEVANT_AUTHORIZED_EVIDENCE")
        self.assertIn("无法回答", result.answer)

    def test_missing_cost_share_and_aftersale_facts_refuse_without_a_guess(self) -> None:
        for code in (
            "MISSING_COST_FACTS",
            "MISSING_SHARE_SETTLEMENT_FACTS",
            "MISSING_AFTERSALE_FACTS",
            "MISSING_AUTHORIZED_AFTERSALES_RULES",
        ):
            with self.subTest(code=code):
                result = unavailable_boundary(code)
                self.assertEqual(result.answer_mode, "evidence_unavailable")
                self.assertEqual(result.reason_code, code)
                self.assertIn("当前无法回答", result.answer)
                self.assertNotIn("{", result.answer)


if __name__ == "__main__":
    unittest.main()
