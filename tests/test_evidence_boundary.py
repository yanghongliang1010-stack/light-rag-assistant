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


if __name__ == "__main__":
    unittest.main()
