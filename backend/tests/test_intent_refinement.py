# =============================================================================
# QA Core 模块说明：backend/tests/test_intent_refinement.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""严格 JSON 意图细化合同，不调用任何模型。"""

from __future__ import annotations

import unittest

from app.intent_refinement import (
    IntentRefinement,
    IntentRefinementError,
    apply_refinement,
    parse_intent_refinement_json,
)
from app.routing import Intent, route_question


class IntentRefinementTests(unittest.TestCase):
    def test_strict_json_accepts_only_whitelisted_shape(self) -> None:
        result = parse_intent_refinement_json(
            '{"intent":"product_analysis","confidence":0.91,"needs_clarification":false}'
        )
        self.assertEqual(result.intent, Intent.PRODUCT_ANALYSIS)
        with self.assertRaisesRegex(IntentRefinementError, "FIELDS_INVALID"):
            parse_intent_refinement_json(
                '{"intent":"product_analysis","confidence":0.91,"needs_clarification":false,"tool":"get_product"}'
            )

    def test_high_risk_deterministic_decision_cannot_be_overridden(self) -> None:
        decision = route_question("给订单 ORD-10001 退款")
        refined = apply_refinement(
            decision,
            IntentRefinement(Intent.PRODUCT_ANALYSIS, 0.99, False),
        )
        self.assertEqual(refined.intent, Intent.HUMAN_CONFIRMATION)

    def test_low_confidence_model_refinement_does_not_change_candidate(self) -> None:
        decision = route_question("P1001 商品多少钱")
        refined = apply_refinement(decision, IntentRefinement(Intent.PRODUCT_ANALYSIS, 0.79, False))
        self.assertEqual(refined, decision)


if __name__ == "__main__":
    unittest.main()
