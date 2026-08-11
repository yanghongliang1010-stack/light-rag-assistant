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

    def test_clear_removes_session_facts(self) -> None:
        self.memory.record("a", "查询 P1001", "结果")
        self.memory.clear("a")
        self.assertEqual(self.memory.facts("a"), {})

    def test_empty_session_id_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "session_id"):
            self.memory.resolve(" ", "问题")


if __name__ == "__main__":
    unittest.main()
