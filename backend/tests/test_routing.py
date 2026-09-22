# =============================================================================
# QA Core 模块说明：backend/tests/test_routing.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import unittest
from unittest.mock import patch

from app.routing import Intent, route_question


class RoutingTests(unittest.TestCase):
    def test_document_rule_routes_to_rag_document(self) -> None:
        decision = route_question("七天无理由规则是什么？")
        self.assertEqual(decision.intent, Intent.RAG_DOCUMENT)
        self.assertEqual(decision.reason_code, "AUTHORIZED_DOCUMENT_REQUIRED")

    def test_generic_shipping_policy_routes_to_rag_document(self) -> None:
        self.assertEqual(route_question("普通商品多久发货？").intent, Intent.RAG_DOCUMENT)

    def test_refund_policy_routes_to_rag_document(self) -> None:
        self.assertEqual(route_question("退款政策是什么？").intent, Intent.RAG_DOCUMENT)

    def test_product_price_routes_to_product_query(self) -> None:
        self.assertEqual(route_question("这个商品多少钱？").intent, Intent.PRODUCT_QUERY)

    def test_product_strategy_routes_to_distinct_product_analysis(self) -> None:
        for question in (
            "帮我分析一下这个耳机怎么卖好一些",
            "P1001 如何推广？",
            "这个商品怎么提升销量？",
        ):
            with self.subTest(question=question):
                decision = route_question(question)
                self.assertEqual(decision.intent, Intent.PRODUCT_ANALYSIS)
                self.assertEqual(decision.reason_code, "PRODUCT_FACT_AND_PERFORMANCE_REQUIRED")

    def test_inventory_is_unavailable_before_product_demo_route(self) -> None:
        decision = route_question("P1001 库存多少？")
        self.assertEqual(decision.intent, Intent.UNAVAILABLE)
        self.assertEqual(decision.reason_code, "MISSING_INVENTORY_SNAPSHOT")

    def test_pilot_tool_mock_routes_inventory_to_product_query(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "QA_CORE_ENV": "pilot",
                "QA_CORE_PILOT_MOCK_TOOLS_ENABLED": "true",
            },
            clear=True,
        ):
            decision = route_question("P1001 库存多少？")
        self.assertEqual(decision.intent, Intent.PRODUCT_QUERY)
        self.assertEqual(decision.reason_code, "MOCK_INVENTORY_SNAPSHOT_AVAILABLE")

    def test_pilot_tool_mock_routes_inventory_list_to_distinct_inventory_query(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "QA_CORE_ENV": "pilot",
                "QA_CORE_PILOT_MOCK_TOOLS_ENABLED": "true",
            },
            clear=True,
        ):
            decision = route_question("库存还剩哪些商品？")
        self.assertEqual(decision.intent, Intent.INVENTORY_QUERY)
        self.assertEqual(decision.reason_code, "MOCK_INVENTORY_LIST_AVAILABLE")

    def test_external_catalog_product_inventory_routes_to_product_query(self) -> None:
        decision = route_question("DUMMY-7 商品库存多少？")
        self.assertEqual(decision.intent, Intent.PRODUCT_QUERY)
        self.assertEqual(decision.reason_code, "EXTERNAL_CATALOG_PRODUCT_QUERY")

    def test_order_number_routes_to_order_query(self) -> None:
        self.assertEqual(route_question("查询 ORD-10001").intent, Intent.ORDER_QUERY)

    def test_logistics_routes_to_order_query(self) -> None:
        self.assertEqual(route_question("它的物流到哪里了？").intent, Intent.ORDER_QUERY)

    def test_document_list_routes_to_document_management(self) -> None:
        self.assertEqual(route_question("知识库里有哪些文档？").intent, Intent.DOCUMENT_MANAGEMENT)

    def test_upload_routes_to_document_management(self) -> None:
        self.assertEqual(route_question("怎么上传资料？").intent, Intent.DOCUMENT_MANAGEMENT)

    def test_refund_has_priority_over_order_query(self) -> None:
        self.assertEqual(route_question("给订单 ORD-10001 退款").intent, Intent.HUMAN_CONFIRMATION)

    def test_change_address_requires_human_confirmation(self) -> None:
        self.assertEqual(route_question("修改订单收货地址").intent, Intent.HUMAN_CONFIRMATION)

    def test_refund_action_has_priority_over_missing_refund_facts(self) -> None:
        self.assertEqual(route_question("帮我处理退款订单").intent, Intent.HUMAN_CONFIRMATION)

    def test_realtime_question_is_unavailable(self) -> None:
        decision = route_question("现在的实时数据与前日对比")
        self.assertEqual(decision.intent, Intent.UNAVAILABLE)
        self.assertEqual(decision.reason_code, "MISSING_REALTIME_FEED")

    def test_refund_rate_question_is_refused_without_refund_facts(self) -> None:
        decision = route_question("本月退款率是多少")
        self.assertEqual(decision.intent, Intent.UNAVAILABLE)
        self.assertEqual(decision.reason_code, "MISSING_REFUND_FACTS")

    def test_cost_and_gross_margin_questions_are_refused_without_cost_facts(self) -> None:
        for question in ("2026 年 1 月的毛利率是多少", "这个商品的成本价是多少"):
            with self.subTest(question=question):
                decision = route_question(question)
                self.assertEqual(decision.intent, Intent.UNAVAILABLE)
                self.assertEqual(decision.reason_code, "MISSING_COST_FACTS")

    def test_revenue_share_questions_are_refused_without_settlement_facts(self) -> None:
        decision = route_question("本月分润金额是多少")
        self.assertEqual(decision.intent, Intent.UNAVAILABLE)
        self.assertEqual(decision.reason_code, "MISSING_SHARE_SETTLEMENT_FACTS")

    def test_after_sale_case_questions_are_refused_without_case_facts(self) -> None:
        decision = route_question("售后工单处理到哪一步了")
        self.assertEqual(decision.intent, Intent.UNAVAILABLE)
        self.assertEqual(decision.reason_code, "MISSING_AFTERSALE_FACTS")

    def test_after_sales_rule_routes_to_authorized_document_search(self) -> None:
        decision = route_question("售后规则是怎么样的")
        self.assertEqual(decision.intent, Intent.RAG_DOCUMENT)
        self.assertEqual(decision.reason_code, "AUTHORIZED_DOCUMENT_REQUIRED")

    def test_live_completion_review_routes_to_authorized_sop(self) -> None:
        decision = route_question("直播结束后如何进行运营复盘？")
        self.assertEqual(decision.intent, Intent.RAG_DOCUMENT)
        self.assertEqual(decision.reason_code, "AUTHORIZED_DOCUMENT_REQUIRED")

    def test_ambiguous_metric_question_requires_clarification(self) -> None:
        decision = route_question("今天销售额与往期对比")
        self.assertEqual(decision.intent, Intent.CLARIFY)
        self.assertEqual(decision.reason_code, "MISSING_QUERY_SCOPE")

    def test_ranked_product_question_without_a_sort_metric_requires_clarification(self) -> None:
        decision = route_question("2026-01-14 销售最好的商品是什么")
        self.assertEqual(decision.intent, Intent.CLARIFY)
        self.assertEqual(decision.reason_code, "MISSING_QUERY_SCOPE")

    def test_explicit_dates_allow_structured_metric_route(self) -> None:
        decision = route_question("比较 2026-01-14 与 2026-01-15 的销售额")
        self.assertEqual(decision.intent, Intent.STRUCTURED_METRIC)
        self.assertEqual(decision.reason_code, "STRUCTURED_DATA_REQUIRED")

    def test_explicit_dates_allow_recorded_profit_route(self) -> None:
        self.assertEqual(
            route_question("比较 2026-01-14 与 2026-01-15 的记录利润").intent,
            Intent.STRUCTURED_METRIC,
        )

    def test_explicit_dates_allow_mixed_analysis_route(self) -> None:
        decision = route_question("分析 2026-01-14 与 2026-01-15 的业绩并参考运营SOP")
        self.assertEqual(decision.intent, Intent.MIXED_ANALYSIS)
        self.assertEqual(decision.reason_code, "MIXED_FACT_AND_RULE")

    def test_explicit_structured_and_rag_evidence_request_routes_to_mixed_analysis(self) -> None:
        decision = route_question("比较 2026-01-14 与 2026-01-15 的销售额并参考运营 SOP")
        self.assertEqual(decision.intent, Intent.MIXED_ANALYSIS)

    def test_route_contains_explainable_reason(self) -> None:
        decision = route_question("商品价格")
        self.assertGreater(decision.confidence, 0.9)
        self.assertIn("商品", decision.reason)

    def test_unknown_question_stays_in_the_non_business_knowledge_route(self) -> None:
        decision = route_question("你能介绍一下自己吗")
        self.assertEqual(decision.intent, Intent.KNOWLEDGE_QA)
        self.assertEqual(decision.reason_code, "DEMO_KNOWLEDGE_QA")

    def test_model_identity_routes_to_local_system_info(self) -> None:
        decision = route_question("你是什么大模型？")
        self.assertEqual(decision.intent, Intent.SYSTEM_INFO)
        self.assertEqual(decision.reason_code, "SYSTEM_CAPABILITY_INFO")

    # ---- 阶段 14：多业务域路由 ----

    def test_expense_id_routes_to_expense_query(self) -> None:
        decision = route_question("报销单 EXP-10001 的审批进度")
        self.assertEqual(decision.intent, Intent.EXPENSE_QUERY)
        self.assertEqual(decision.reason_code, "EXPENSE_ID_QUERY")

    def test_lead_id_routes_to_lead_query(self) -> None:
        decision = route_question("商机 LEAD-10001 现在是什么状态")
        self.assertEqual(decision.intent, Intent.LEAD_QUERY)
        self.assertEqual(decision.reason_code, "LEAD_ID_QUERY")

    def test_refund_id_routes_to_refund_query(self) -> None:
        decision = route_question("退款单 RFD-10001 的进度")
        self.assertEqual(decision.intent, Intent.REFUND_QUERY)
        self.assertEqual(decision.reason_code, "REFUND_ID_QUERY")

    def test_refund_write_action_still_needs_human_confirmation(self) -> None:
        decision = route_question("帮我处理退款单 RFD-10001")
        self.assertEqual(decision.intent, Intent.HUMAN_CONFIRMATION)

    def test_refund_rate_question_still_refused_without_metric_pipeline(self) -> None:
        decision = route_question("退款单 RFD-10001 的退款金额是多少")
        self.assertEqual(decision.intent, Intent.UNAVAILABLE)
        self.assertEqual(decision.reason_code, "MISSING_REFUND_FACTS")

    def test_finance_metric_with_explicit_date_routes_to_finance_metric(self) -> None:
        decision = route_question("2026-01-15 的报销金额")
        self.assertEqual(decision.intent, Intent.FINANCE_METRIC)
        self.assertEqual(decision.reason_code, "FINANCE_METRIC_DATA_REQUIRED")

    def test_finance_metric_without_date_requires_clarification(self) -> None:
        decision = route_question("本月报销金额是多少")
        self.assertEqual(decision.intent, Intent.CLARIFY)
        self.assertEqual(decision.reason_code, "MISSING_QUERY_SCOPE")

    def test_crm_metric_with_explicit_date_routes_to_crm_metric(self) -> None:
        decision = route_question("2026-01-15 的商机金额")
        self.assertEqual(decision.intent, Intent.CRM_METRIC)
        self.assertEqual(decision.reason_code, "CRM_METRIC_DATA_REQUIRED")

    def test_crm_lead_count_with_explicit_date_routes_to_crm_metric(self) -> None:
        decision = route_question("比较 2026-01-14 与 2026-01-15 的新增线索数")
        self.assertEqual(decision.intent, Intent.CRM_METRIC)

    def test_recent_range_metric_routes_to_trend_metric(self) -> None:
        decision = route_question("截至 2026-01-16 近3天销售额趋势")
        self.assertEqual(decision.intent, Intent.TREND_METRIC)
        self.assertEqual(decision.reason_code, "TREND_DATA_REQUIRED")

    def test_recent_week_without_explicit_dates_requires_clarification(self) -> None:
        decision = route_question("近一周销售额怎么样")
        self.assertEqual(decision.intent, Intent.CLARIFY)

    def test_expense_policy_routes_to_authorized_document(self) -> None:
        decision = route_question("报销制度是什么？")
        self.assertEqual(decision.intent, Intent.RAG_DOCUMENT)
        self.assertEqual(decision.reason_code, "AUTHORIZED_DOCUMENT_REQUIRED")

    def test_crm_follow_up_sop_routes_to_authorized_document(self) -> None:
        decision = route_question("商机跟进流程怎么执行？")
        self.assertEqual(decision.intent, Intent.RAG_DOCUMENT)


if __name__ == "__main__":
    unittest.main()
