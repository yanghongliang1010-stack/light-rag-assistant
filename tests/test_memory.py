import unittest

from app.memory import ConversationMemory


class ConversationMemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.memory = ConversationMemory()

    def test_order_fact_is_extracted(self) -> None:
        self.memory.record("a", "查询 ORD-10001", "结果")
        self.assertEqual(self.memory.facts("a")["order_id"], "ORD-10001")

    def test_product_fact_is_extracted(self) -> None:
        self.memory.record("a", "查询 P1001", "结果")
        self.assertEqual(self.memory.facts("a")["product_id"], "P1001")

    def test_external_catalog_product_fact_is_extracted(self) -> None:
        self.memory.record("a", "查询 DUMMY-7", "结果")
        self.assertEqual(self.memory.facts("a")["product_id"], "DUMMY-7")

    def test_order_pronoun_is_resolved(self) -> None:
        self.memory.record("a", "查询 ORD-10001", "结果")
        self.assertIn("ORD-10001", self.memory.resolve("a", "这个订单到哪了？"))

    def test_product_pronoun_is_resolved(self) -> None:
        self.memory.record("a", "查询 P1001", "结果")
        self.assertIn("P1001", self.memory.resolve("a", "它多少钱？"))

    def test_sessions_are_isolated(self) -> None:
        self.memory.record("a", "查询 ORD-10001", "结果")
        self.memory.record("b", "查询 ORD-20002", "结果")
        self.assertIn("ORD-10001", self.memory.resolve("a", "这个订单呢？"))
        self.assertIn("ORD-20002", self.memory.resolve("b", "这个订单呢？"))

    def test_only_eight_recent_turns_are_kept(self) -> None:
        for index in range(12):
            self.memory.record("a", f"问题 {index}", f"回答 {index}")
        self.assertEqual(self.memory.turn_count("a"), 8)

    def test_only_allowlisted_low_risk_preferences_are_saved(self) -> None:
        self.memory.record("a", "请用中文简洁回答，销售额是 999 元", "结果：999 元")

        self.assertEqual(
            self.memory.facts("a"),
            {"answer_style": "concise", "answer_language": "zh-CN"},
        )

    def test_business_fact_cannot_be_exposed_or_used_if_memory_is_tainted(self) -> None:
        self.memory.record("a", "查询 P1001", "结果")
        self.memory._sessions["a"].facts.update(
            {
                "inventory": "999",
                "sales_volume": "888",
                "sales_amount": "777",
                "after_sales_rule": "无限期退款",
            }
        )

        facts = self.memory.facts("a")

        self.assertEqual(facts["product_id"], "P1001")
        self.assertNotIn("inventory", facts)
        self.assertNotIn("sales_volume", facts)
        self.assertNotIn("sales_amount", facts)
        self.assertNotIn("after_sales_rule", facts)
        self.assertNotIn("999", self.memory.resolve("a", "它多少钱？"))

    def test_session_expires_after_short_inactivity_window(self) -> None:
        now = [100.0]
        memory = ConversationMemory(session_ttl_seconds=30, clock=lambda: now[0])
        memory.record("a", "查询 P1001", "结果")
        now[0] = 130.0

        self.assertEqual(memory.facts("a"), {})
        self.assertEqual(memory.turn_count("a"), 0)

    def test_clear_removes_session_facts(self) -> None:
        self.memory.record("a", "查询 P1001", "结果")
        self.assertTrue(self.memory.clear("a"))
        self.assertEqual(self.memory.facts("a"), {})
        self.assertFalse(self.memory.clear("a"))

    def test_empty_session_id_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "session_id"):
            self.memory.resolve(" ", "问题")


if __name__ == "__main__":
    unittest.main()
