# =============================================================================
# QA Core 模块说明：backend/tests/test_memory.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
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

    def test_product_name_followup_is_resolved(self) -> None:
        self.memory.record("a", "查询 P1001", "结果", product_id="P1001")
        self.assertIn("P1001", self.memory.resolve("a", "帮我分析一下这个耳机怎么卖好一些"))

    def test_product_analysis_continuation_keeps_entity_and_task_without_raw_history(self) -> None:
        self.memory.record_execution_context(
            "a",
            intent="product_analysis",
            resolved_question="分析 P1001 怎么卖得更好",
            tool_names=("get_product", "get_product_performance"),
        )

        resolved = self.memory.resolve("a", "下一步怎么优化？")
        context = self.memory.context("a")

        self.assertIn("P1001", resolved)
        self.assertIn("商品经营分析", resolved)
        self.assertEqual(context.active_intent, "product_analysis")
        self.assertEqual(context.entity_type, "product")
        self.assertEqual(context.entity_id, "P1001")
        self.assertEqual(context.tool_names, ("get_product", "get_product_performance"))
        self.assertNotIn("怎么卖得更好", self.memory.facts("a").values())

    def test_safe_context_can_be_restored_after_process_restart(self) -> None:
        class Repository:
            def __init__(self) -> None:
                self.rows: dict[str, tuple[dict[str, str], int]] = {}

            def load(self, session_id: str):
                return self.rows.get(session_id)

            def save(self, session_id: str, facts: dict[str, str], recent_turn_count: int):
                self.rows[session_id] = (dict(facts), recent_turn_count)

            def clear(self, session_id: str) -> bool:
                return self.rows.pop(session_id, None) is not None

        repository = Repository()
        first = ConversationMemory(context_repository=repository)
        first.record_execution_context(
            "restart-session",
            intent="product_analysis",
            resolved_question="分析 P1001 怎么卖得更好",
            tool_names=("get_product", "get_product_performance"),
        )
        restarted = ConversationMemory(context_repository=repository)

        self.assertIn("P1001", restarted.resolve("restart-session", "继续分析怎么优化"))
        self.assertEqual(restarted.context("restart-session").active_intent, "product_analysis")
        self.assertEqual(restarted.recent_context("restart-session"), ())
        self.assertTrue(restarted.clear("restart-session"))
        self.assertEqual(restarted.facts("restart-session"), {})

    def test_execution_context_rejects_untrusted_intent_tool_and_business_values(self) -> None:
        self.memory.record_execution_context(
            "a",
            intent="product_analysis; DROP",
            resolved_question="分析 P1001；销售额 999 元",
            tool_names=("get_product", "bad-tool", "sales=999"),
        )

        facts = self.memory.facts("a")

        self.assertEqual(facts["product_id"], "P1001")
        self.assertNotIn("active_intent", facts)
        self.assertEqual(facts["last_tool_names"], "get_product")
        self.assertNotIn("999", " ".join(facts.values()))

    def test_non_product_entities_can_be_resolved_by_safe_reference(self) -> None:
        self.memory.record_execution_context(
            "a",
            intent="expense_query",
            resolved_question="查看 EXP-10001 的报销审批进度",
            tool_names=("get_expense_snapshot",),
        )

        self.assertIn("EXP-10001", self.memory.resolve("a", "这个报销单下一步是什么？"))

    def test_sessions_are_isolated(self) -> None:
        self.memory.record("a", "查询 ORD-10001", "结果")
        self.memory.record("b", "查询 ORD-20002", "结果")
        self.assertIn("ORD-10001", self.memory.resolve("a", "这个订单呢？"))
        self.assertIn("ORD-20002", self.memory.resolve("b", "这个订单呢？"))

    def test_only_eight_recent_turns_are_kept(self) -> None:
        for index in range(12):
            self.memory.record("a", f"问题 {index}", f"回答 {index}")
        self.assertEqual(self.memory.turn_count("a"), 8)

    def test_default_memory_does_not_retain_question_or_answer_text(self) -> None:
        self.memory.record("a", "完整问题不应保存", "完整回答不应保存")

        self.assertEqual(self.memory.recent_context("a"), ())

    def test_mock_memory_retains_only_three_bounded_recent_turns(self) -> None:
        memory = ConversationMemory(retain_recent_turns=True)
        for index in range(4):
            memory.record("a", f"问题 {index}", f"回答 {index}")

        context = memory.recent_context("a")

        self.assertEqual([turn.user_text for turn in context], ["问题 1", "问题 2", "问题 3"])
        self.assertEqual([turn.assistant_text for turn in context], ["回答 1", "回答 2", "回答 3"])

    def test_mock_recent_context_expires_and_is_cleared_with_session(self) -> None:
        now = [100.0]
        memory = ConversationMemory(
            retain_recent_turns=True,
            session_ttl_seconds=30,
            clock=lambda: now[0],
        )
        memory.record("a", "问题", "回答")
        self.assertEqual(len(memory.recent_context("a")), 1)
        self.assertTrue(memory.clear("a"))
        self.assertEqual(memory.recent_context("a"), ())
        memory.record("a", "问题", "回答")
        now[0] = 130.0
        self.assertEqual(memory.recent_context("a"), ())

    def test_mock_memory_merges_numbered_reply_with_latest_assistant_option(self) -> None:
        memory = ConversationMemory(retain_recent_turns=True)
        memory.record(
            "a",
            "我想查看运营数据",
            "请选择查询范围：\n1. 商品价格\n2. 库存情况\n3. 订单状态",
        )

        resolved = memory.resolve_numbered_continuation("a", "2")

        self.assertIn("我想查看运营数据", resolved)
        self.assertIn("用户选择第 2 项：库存情况", resolved)

    def test_mock_memory_does_not_guess_numbered_reply_without_options(self) -> None:
        memory = ConversationMemory(retain_recent_turns=True)
        memory.record("a", "我想查看运营数据", "请告诉我具体要查询哪一项。")

        self.assertEqual(memory.resolve_numbered_continuation("a", "2"), "2")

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
