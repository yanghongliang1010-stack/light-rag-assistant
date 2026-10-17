"""Native runtime domain paths use isolated public SQLite facts and never a model."""

from __future__ import annotations

import json
import tempfile
import unittest
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from unittest.mock import patch

from app.agent_execution_policy import AgentExecutionPolicyResolver
from app.ai_metrics import AiRuntimeMetrics
from app.commerce import CommerceStore
from app.document_store import DocumentStore
from app.memory import ConversationMemory
from app.multi_agent_control_plane import build_default_control_plane
from app.routing import Intent, RouteDecision
from app.service import EcommerceAssistant
from app.structured_metrics import MetricName
from evaluation.database_cases import PublicDatabaseFixture


class NativeUnconfiguredDomainTests(unittest.TestCase):
    """Proves missing branches without depending on database fixture construction."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        self.assistant = EcommerceAssistant(
            DocumentStore(root / "docs"), CommerceStore(root), ConversationMemory()
        )

        guard = patch(
            "app.service.answer_question",
            side_effect=AssertionError("Missing native services must not call a model"),
        )
        guard.start()
        self.addCleanup(guard.stop)
        metrics = patch("app.service.ai_runtime_metrics", AiRuntimeMetrics())
        metrics.start()
        self.addCleanup(metrics.stop)

    def _refuse(self, question):
        result = self.assistant.handle("public-missing-native", question)
        self.assertEqual(result.answer_mode, "evidence_unavailable")
        self.assertIsNone(result.metric_evidence)
        self.assertEqual(result.sources, [])

    def test_missing_finance(self):
        self._refuse("2026-01-15 的报销金额")

    def test_missing_crm(self):
        self._refuse("2026-01-15 的商机金额")

    def test_missing_trend(self):
        self._refuse("截至2026-01-15近3天销售额趋势")

    def test_missing_expense_snapshot(self):
        self._refuse("查询 EXP-10001 的审批进度")

    def test_missing_lead_snapshot(self):
        self._refuse("查询 LEAD-10001 的状态")

    def test_missing_refund_snapshot(self):
        self._refuse("查询 RFD-10001 的退款进度")


class NativeInventoryQualityTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.products = [
            {
                "product_id": f"P{1001 + index}",
                "name": f"公开商品{index + 1}",
                "price": 10.0,
                "stock": index + 1 if index < 23 else 0,
                "status": "在售",
                "description": "公开合成测试资料",
            }
            for index in range(24)
        ]
        (self.root / "products.json").write_text(
            json.dumps(self.products, ensure_ascii=False), encoding="utf-8"
        )
        self.commerce = CommerceStore(self.root)
        self.assistant = EcommerceAssistant(
            DocumentStore(self.root / "documents"), self.commerce, ConversationMemory()
        )
        guard = patch(
            "app.service.answer_question",
            side_effect=AssertionError("Inventory facts must not call a model"),
        )
        guard.start()
        self.addCleanup(guard.stop)
        metrics = patch("app.service.ai_runtime_metrics", AiRuntimeMetrics())
        metrics.start()
        self.addCleanup(metrics.stop)

    def _ask(self, environment):
        with patch.dict("os.environ", environment, clear=True):
            return self.assistant.handle("public-inventory", "库存还剩哪些商品？")

    def test_explicit_dev_mock_reads_inventory_with_readonly_list_tool(self):
        result = self._ask({"QA_CORE_ENV": "dev", "QA_CORE_MOCK_SYSTEM_ENABLED": "true"})
        self.assertEqual(result.decision.intent, Intent.INVENTORY_QUERY)
        self.assertEqual(result.answer_mode, "local_tool")
        self.assertEqual(result.tool_names, ("list_inventory",))
        self.assertIn("P1001 公开商品1", result.answer)
        self.assertIn("public-synthetic-catalog", result.answer)
        self.assertIn("public-synthetic-v1", result.answer)
        policy = AgentExecutionPolicyResolver(build_default_control_plane()).resolve_for_intent(
            result.decision.intent
        )
        self.assertTrue(set(result.tool_names).issubset(policy.allowed_tool_names))

    def test_pilot_requires_its_explicit_mock_tool_switch(self):
        result = self._ask({"QA_CORE_ENV": "pilot", "QA_CORE_PILOT_MOCK_TOOLS_ENABLED": "true"})
        self.assertEqual(result.tool_names, ("list_inventory",))
        self.assertIn("仅用于公开合成测试", result.answer)

    def test_production_mock_flags_cannot_expose_catalog_stock(self):
        with patch.object(self.commerce, "list_products", side_effect=AssertionError("No read")):
            result = self._ask(
                {
                    "QA_CORE_ENV": "production",
                    "QA_CORE_MOCK_SYSTEM_ENABLED": "true",
                    "QA_CORE_PILOT_MOCK_TOOLS_ENABLED": "true",
                }
            )
        self.assertEqual(result.answer_mode, "evidence_unavailable")
        self.assertEqual(result.degraded_reason, "MISSING_INVENTORY_SNAPSHOT")
        self.assertEqual(result.tool_names, ())

    def test_pilot_without_mock_switch_does_not_read_catalog(self):
        with patch.object(self.commerce, "list_products", side_effect=AssertionError("No read")):
            result = self._ask({"QA_CORE_ENV": "pilot"})
        self.assertEqual(result.degraded_reason, "MISSING_INVENTORY_SNAPSHOT")
        self.assertEqual(result.tool_names, ())

    def test_stale_mock_route_cannot_bypass_service_mode_guard(self):
        decision = RouteDecision(
            Intent.INVENTORY_QUERY, 0.95, "公开合成库存查询", "MOCK_INVENTORY_LIST_AVAILABLE"
        )
        with (
            patch("app.service.route_question", return_value=decision),
            patch.object(self.commerce, "list_products", side_effect=AssertionError("No read")),
        ):
            result = self._ask({"QA_CORE_ENV": "pilot"})
        self.assertEqual(result.answer_mode, "evidence_unavailable")
        self.assertEqual(result.degraded_reason, "MISSING_INVENTORY_SNAPSHOT")

    def test_inventory_output_excludes_zero_stock_and_respects_tool_limit(self):
        result = self._ask({"QA_CORE_ENV": "test", "QA_CORE_MOCK_SYSTEM_ENABLED": "true"})
        self.assertEqual(sum(line.startswith("- ") for line in result.answer.splitlines()), 20)
        self.assertNotIn("P1021 ", result.answer)
        self.assertNotIn("P1024 ", result.answer)
        self.assertIn("展示 20 项", result.answer)

    def test_empty_mock_snapshot_is_a_verified_empty_inventory(self):
        self.commerce.products = []
        result = self._ask({"QA_CORE_ENV": "test", "QA_CORE_MOCK_SYSTEM_ENABLED": "true"})
        self.assertEqual(result.answer_mode, "local_tool")
        self.assertEqual(result.tool_names, ("list_inventory",))
        self.assertIn("没有可用库存", result.answer)

    def test_inventory_tool_failure_refuses_instead_of_returning_empty_stock(self):
        with patch.object(self.commerce, "list_products", side_effect=RuntimeError("Unavailable")):
            result = self._ask({"QA_CORE_ENV": "dev", "QA_CORE_MOCK_SYSTEM_ENABLED": "true"})
        self.assertEqual(result.answer_mode, "evidence_unavailable")
        self.assertEqual(result.degraded_reason, "CONNECTOR_EXECUTION_UNAVAILABLE")
        self.assertEqual(result.tool_names, ())
        self.assertNotIn("没有可用库存", result.answer)

    def test_external_catalog_cannot_be_labeled_a_public_mock_snapshot(self):
        with (
            patch.object(self.commerce, "catalog_source", "external_catalog_dummyjson_v1"),
            patch.object(self.commerce, "list_products", side_effect=AssertionError("No read")),
        ):
            result = self._ask({"QA_CORE_ENV": "dev", "QA_CORE_MOCK_SYSTEM_ENABLED": "true"})
        self.assertEqual(result.answer_mode, "evidence_unavailable")
        self.assertEqual(result.degraded_reason, "MISSING_INVENTORY_SNAPSHOT")
        self.assertEqual(result.tool_names, ())


class NativeDomainQualityTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.fixture = PublicDatabaseFixture(self.root)
        self.addCleanup(self.fixture.close)
        self.documents = DocumentStore(self.root / "documents")
        self.commerce = CommerceStore(self.root / "commerce")
        self.memory = ConversationMemory()
        self.model_guard = patch(
            "app.service.answer_question",
            side_effect=AssertionError("Native business facts must not use knowledge fallback"),
        )
        self.model_guard.start()
        self.addCleanup(self.model_guard.stop)
        metrics = patch("app.service.ai_runtime_metrics", AiRuntimeMetrics())
        metrics.start()
        self.addCleanup(metrics.stop)

    def _assistant(
        self,
        *,
        retail=True,
        finance=True,
        crm=True,
        finance_service=None,
        crm_service=None,
        retail_service=None,
    ):
        assistant = EcommerceAssistant(
            self.documents,
            self.commerce,
            self.memory,
            structured_metrics=retail_service
            or (self.fixture.services["retail"] if retail else None),
            finance_metrics=finance_service
            or (self.fixture.services["finance"] if finance else None),
            crm_metrics=crm_service or (self.fixture.services["crm"] if crm else None),
        )
        return assistant

    def _verify_success(self, assistant, question, domain, metric, tool, mode="controlled_metric"):
        result = assistant.handle("public-native", question)
        self.assertEqual(result.answer_mode, mode)
        self.assertIsNotNone(result.metric_evidence)
        self.assertEqual(result.metric_evidence.metric, metric.value)
        self.assertEqual(result.metric_evidence.source_system, f"public-chain-{domain}")
        self.assertEqual(result.metric_evidence.data_version_key, self.fixture.versions[domain])
        for day in result.metric_evidence.business_dates:
            expected = self.fixture.gold[metric][day]
            if metric == MetricName.RECORDED_PROFIT_RATE and expected is not None:
                expected *= Decimal(100)
            if expected is not None:
                number = str(expected.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                self.assertIn(f"{day.isoformat()} {number}", result.answer)
        self.assertEqual(result.tool_names, (tool,))
        policy = AgentExecutionPolicyResolver(build_default_control_plane()).resolve_for_intent(
            result.decision.intent
        )
        self.assertTrue(set(result.tool_names).issubset(policy.allowed_tool_names))
        return result

    def _verify_refusal(self, assistant, question, reason):
        result = assistant.handle("public-native", question)
        self.assertEqual(result.answer_mode, "evidence_unavailable")
        self.assertEqual(result.degraded_reason, reason)
        self.assertIsNone(result.metric_evidence)
        self.assertEqual(result.sources, [])
        self.assertEqual(result.tool_names, ())
        return result

    def test_retail_reads_real_published_sql_and_records_tool(self):
        self._verify_success(
            self._assistant(),
            "2026-01-15 的销售额",
            "retail",
            MetricName.SALES_AMOUNT,
            "query_metric",
        )

    def test_trend_reads_three_real_days_and_uses_trend_renderer(self):
        result = self._verify_success(
            self._assistant(),
            "截至2026-01-15近3天销售额趋势",
            "retail",
            MetricName.SALES_AMOUNT,
            "query_metric",
            "controlled_trend",
        )
        self.assertEqual(result.decision.intent, Intent.TREND_METRIC)
        self.assertEqual(len(result.metric_evidence.business_dates), 3)
        self.assertIn("近 3 天", result.answer)

    def test_finance_uses_only_published_finance_facts(self):
        result = self._verify_success(
            self._assistant(),
            "2026-01-15 的报销金额",
            "finance",
            MetricName.EXPENSE_AMOUNT,
            "query_finance_metric",
        )
        self.assertEqual(result.decision.intent, Intent.FINANCE_METRIC)

    def test_crm_uses_only_published_pipeline_facts(self):
        result = self._verify_success(
            self._assistant(),
            "2026-01-15 的商机金额",
            "crm",
            MetricName.PIPELINE_AMOUNT,
            "query_crm_metric",
        )
        self.assertEqual(result.decision.intent, Intent.CRM_METRIC)

    def test_crm_count_records_the_crm_tool(self):
        self._verify_success(
            self._assistant(),
            "2026-01-15 的线索数",
            "crm",
            MetricName.LEAD_COUNT,
            "query_crm_metric",
        )

    def test_finance_trend_retains_domain_tool_and_uses_trend_renderer(self):
        result = self._verify_success(
            self._assistant(),
            "截至2026-01-15近3天报销金额趋势",
            "finance",
            MetricName.EXPENSE_AMOUNT,
            "query_finance_metric",
            "controlled_trend",
        )
        self.assertEqual(result.decision.intent, Intent.FINANCE_METRIC)
        self.assertEqual(len(result.metric_evidence.business_dates), 3)
        self.assertIn("近 3 天", result.answer)

    def test_crm_trend_retains_domain_tool_and_uses_trend_renderer(self):
        result = self._verify_success(
            self._assistant(),
            "截至2026-01-15近3天线索数趋势",
            "crm",
            MetricName.LEAD_COUNT,
            "query_crm_metric",
            "controlled_trend",
        )
        self.assertEqual(result.decision.intent, Intent.CRM_METRIC)
        self.assertEqual(len(result.metric_evidence.business_dates), 3)
        self.assertIn("近 3 天", result.answer)

    def test_retail_service_absent_refuses(self):
        self._verify_refusal(
            self._assistant(retail=False), "2026-01-15 的销售额", "METRIC_SERVICE_NOT_CONFIGURED"
        )

    def test_trend_service_absent_refuses_without_domain_substitution(self):
        self._verify_refusal(
            self._assistant(retail=False),
            "截至2026-01-15近3天销售额趋势",
            "METRIC_SERVICE_NOT_CONFIGURED",
        )

    def test_finance_service_absent_refuses_without_retail_substitution(self):
        self._verify_refusal(
            self._assistant(finance=False), "2026-01-15 的报销金额", "METRIC_SERVICE_NOT_CONFIGURED"
        )

    def test_crm_service_absent_refuses_without_retail_substitution(self):
        self._verify_refusal(
            self._assistant(crm=False), "2026-01-15 的商机金额", "METRIC_SERVICE_NOT_CONFIGURED"
        )

    def test_finance_wrong_domain_service_rejects(self):
        self._verify_refusal(
            self._assistant(finance_service=self.fixture.services["retail"]),
            "2026-01-15 的报销金额",
            "METRIC_NOT_ALLOWLISTED",
        )

    def test_crm_wrong_domain_service_rejects(self):
        self._verify_refusal(
            self._assistant(crm_service=self.fixture.services["finance"]),
            "2026-01-15 的商机金额",
            "METRIC_NOT_ALLOWLISTED",
        )

    def test_retail_wrong_domain_service_rejects(self):
        self._verify_refusal(
            self._assistant(retail_service=self.fixture.services["crm"]),
            "2026-01-15 的销售额",
            "METRIC_NOT_ALLOWLISTED",
        )

    def test_expense_snapshot_absent_never_uses_knowledge_fallback(self):
        self._verify_refusal(
            self._assistant(), "查询 EXP-10001 的审批进度", "SNAPSHOT_SERVICE_NOT_CONFIGURED"
        )

    def test_lead_snapshot_absent_never_uses_knowledge_fallback(self):
        self._verify_refusal(
            self._assistant(), "查询 LEAD-10001 的状态", "SNAPSHOT_SERVICE_NOT_CONFIGURED"
        )

    def test_refund_snapshot_absent_never_uses_knowledge_fallback(self):
        self._verify_refusal(
            self._assistant(), "查询 RFD-10001 的退款进度", "SNAPSHOT_SERVICE_NOT_CONFIGURED"
        )

    def test_sql_injection_across_all_metric_domains_is_rejected(self):
        for label in ("销售额", "报销金额", "商机金额"):
            with self.subTest(label=label):
                self._verify_refusal(
                    self._assistant(), f"2026-01-15 的{label}; DROP TABLE fact", "UNSAFE_QUERY_TEXT"
                )


if __name__ == "__main__":
    unittest.main()
