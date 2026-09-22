# =============================================================================
# QA Core 模块说明：backend/tests/test_tool_registry.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""只读 Tool Registry 的白名单、参数、权限和结果合同。"""

from __future__ import annotations

import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from app.authorized_rag import AuthorizedRagResult, RagEvidence
from app.commerce import CommerceStore
from app.connector_contract import PUBLIC_SYNTHETIC_MOCK_CONTRACT
from app.retrieval import SearchResult
from app.structured_metrics import (
    MetricName,
    MetricQueryPlan,
    MetricQueryResult,
    StructuredMetricError,
)
from app.tool_registry import (
    ProductToolInput,
    ToolAccessContext,
    ToolDefinition,
    ToolRegistry,
    ToolResult,
    create_read_only_tool_registry,
)


class ToolRegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        (root / "products.json").write_text(
            '[{"product_id":"P1001","name":"商品一","price":9.9,"stock":8,"status":"In Stock","description":"x"}]',
            encoding="utf-8",
        )
        (root / "orders.json").write_text(
            '[{"order_id":"O1001","product_id":"P1001","product_name":"商品一","amount":9.9,"status":"paid","logistics":"pending"}]',
            encoding="utf-8",
        )
        self.metrics = _MetricsStub()
        self.rag = _RagStub()
        self.registry = create_read_only_tool_registry(
            commerce=CommerceStore(root), structured_metrics=self.metrics, authorized_rag=self.rag
        )
        self.owner = ToolAccessContext(actor_role="owner")

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_registry_exposes_exactly_eleven_read_only_contracts(self) -> None:
        contracts = self.registry.list_contracts()
        self.assertEqual(
            [item["name"] for item in contracts],
            [
                "get_expense_snapshot",
                "get_lead_snapshot",
                "get_order_snapshot",
                "get_product",
                "get_product_performance",
                "get_refund_snapshot",
                "list_inventory",
                "query_crm_metric",
                "query_finance_metric",
                "query_metric",
                "search_authorized_knowledge",
            ],
        )
        self.assertTrue(all(item["read_only"] for item in contracts))
        self.assertTrue(
            all(item["input_schema"]["additionalProperties"] is False for item in contracts)
        )
        self.assertTrue(all(item["connector"]["read_only"] for item in contracts))
        self.assertEqual(
            {item["connector"]["connector_key"] for item in contracts},
            {"public-synthetic-mock"},
        )
        self.assertEqual(
            {item["connector"]["adapter_mode"] for item in contracts},
            {"mock_public_synthetic"},
        )
        self.assertEqual(
            {item["connector"]["evidence_contract_version"] for item in contracts},
            {"public-synthetic-connector-v1"},
        )

    def test_write_tool_registration_is_rejected_before_any_handler_can_run(self) -> None:
        registry = ToolRegistry()
        with self.assertRaisesRegex(ValueError, "TOOL_WRITE_OPERATION_FORBIDDEN"):
            registry.register(
                ToolDefinition(
                    name="inventory_adjustment",
                    description="未来写操作不得在当前注册表登记。",
                    input_model=ProductToolInput,
                    handler=lambda _input: ToolResult(
                        success=True,
                        tool_name="inventory_adjustment",
                    ),
                    read_only=False,
                )
            )

    def test_connector_rejects_success_payload_that_does_not_match_public_schema(self) -> None:
        registry = ToolRegistry()
        registry.register(
            ToolDefinition(
                name="get_product",
                description="测试错误输出合同。",
                input_model=ProductToolInput,
                handler=lambda _input: ToolResult(
                    success=True,
                    tool_name="get_product",
                    data={"product_id": "P1001"},
                ),
                connector_contract=PUBLIC_SYNTHETIC_MOCK_CONTRACT,
            )
        )

        result = registry.execute("get_product", {"product_id": "P1001"}, context=self.owner)

        self.assertFalse(result.success)
        self.assertEqual(result.error_code, "CONNECTOR_OUTPUT_SCHEMA_INVALID")

    def test_metric_tool_uses_allowlisted_plan_and_returns_version(self) -> None:
        result = self.registry.execute(
            "query_metric",
            {"metric": "sales_amount", "business_dates": ["2026-01-15"]},
            context=self.owner,
        )
        self.assertTrue(result.success)
        self.assertEqual(self.metrics.plans[0].metric, MetricName.SALES_AMOUNT)
        self.assertEqual(result.data["data_version_key"], "public-synthetic-v1")

    def test_internal_evidence_cannot_enter_public_tool_payload(self) -> None:
        result = self.registry.execute(
            "query_metric",
            {"metric": "sales_amount", "business_dates": ["2026-01-15"]},
            context=self.owner,
        )

        self.assertIsInstance(result.internal_artifact, MetricQueryResult)
        self.assertNotIn("internal_artifact", result.public_payload())
        self.assertEqual(result.public_payload()["data"], result.data)

    def test_unknown_field_is_rejected_before_handler(self) -> None:
        result = self.registry.execute(
            "query_metric",
            {"metric": "sales_amount", "business_dates": ["2026-01-15"], "sql": "select *"},
            context=self.owner,
        )
        self.assertFalse(result.success)
        self.assertEqual(result.error_code, "TOOL_ARGUMENT_INVALID")
        self.assertEqual(self.metrics.plans, [])

    def test_permissions_and_unknown_tool_are_stable(self) -> None:
        denied = self.registry.execute(
            "get_product", {"product_id": "P1001"}, context=ToolAccessContext(actor_role="viewer")
        )
        missing = self.registry.execute("drop_database", {}, context=self.owner)
        self.assertEqual(denied.error_code, "TOOL_ACCESS_DENIED")
        self.assertEqual(missing.error_code, "TOOL_NOT_FOUND")

    def test_agent_policy_is_checked_before_parameter_validation_and_handler(self) -> None:
        context = ToolAccessContext(
            actor_role="owner",
            agent_key="product-evidence",
            allowed_tool_names=frozenset({"get_product"}),
            policy_ref="policy-1",
            require_agent_policy=True,
        )
        denied = self.registry.execute(
            "query_metric",
            {"metric": "sales_amount", "business_dates": ["2026-01-15"]},
            context=context,
        )
        missing_policy = self.registry.execute(
            "get_product",
            {"product_id": "P1001"},
            context=ToolAccessContext(actor_role="owner", require_agent_policy=True),
        )
        self.assertEqual(denied.error_code, "TOOL_POLICY_DENIED")
        self.assertEqual(missing_policy.error_code, "TOOL_POLICY_REQUIRED")
        self.assertEqual(self.metrics.plans, [])

    def test_product_order_and_authorized_knowledge_are_scoped(self) -> None:
        product = self.registry.execute("get_product", {"product_id": "P1001"}, context=self.owner)
        order = self.registry.execute(
            "get_order_snapshot", {"order_id": "O1001"}, context=self.owner
        )
        knowledge = self.registry.execute(
            "search_authorized_knowledge", {"question": "售后规则"}, context=self.owner
        )
        self.assertEqual(product.data["stock"], 8)
        self.assertNotIn("description", product.data)
        self.assertEqual(order.data["order_id"], "O1001")
        self.assertNotIn("customer", order.data)
        self.assertEqual(knowledge.data["knowledge_base_version_key"], "kb-public-v1")
        self.assertEqual(self.rag.top_ks, [1])

    def test_inventory_list_returns_only_public_stock_snapshot_fields(self) -> None:
        result = self.registry.execute("list_inventory", {}, context=self.owner)

        self.assertTrue(result.success)
        self.assertEqual(
            result.data["items"],
            [{"product_id": "P1001", "name": "商品一", "stock": 8, "status": "In Stock"}],
        )
        self.assertEqual(result.data["data_version_key"], "public-synthetic-v1")

    def test_failures_are_logged_without_arguments_or_results(self) -> None:
        with patch("app.tool_registry.log_event") as log_event:
            result = self.registry.execute(
                "get_product", {"product_id": "UNKNOWN"}, context=self.owner
            )
        self.assertEqual(result.error_code, "PRODUCT_NOT_FOUND")
        _, kwargs = log_event.call_args
        self.assertEqual(kwargs["tool_name"], "get_product")
        self.assertNotIn("arguments", kwargs)
        self.assertNotIn("data", kwargs)


class _MetricsStub:
    source_system = "public-synthetic"

    def __init__(self) -> None:
        self.plans: list[MetricQueryPlan] = []

    def execute(self, plan: MetricQueryPlan) -> MetricQueryResult:
        self.plans.append(plan)
        if plan.metric == MetricName.RECORDED_PROFIT:
            raise StructuredMetricError("NO_DATA")
        return MetricQueryResult(
            plan=plan,
            data_version_id="data-public-v1",
            data_version_key="public-synthetic-v1",
            values_by_date=((date(2026, 1, 15), Decimal("12.34")),),
        )


class _RagStub:
    def __init__(self) -> None:
        self.top_ks: list[int] = []

    def search(self, _question: str, *, top_k: int) -> AuthorizedRagResult:
        self.top_ks.append(top_k)
        return AuthorizedRagResult(
            text="已授权资料摘录。",
            sources=[SearchResult("片段", 0.9, 1, "policy.txt", "doc-v1")],
            evidence=RagEvidence(
                "kb-id", "kb-public-v1", "retrieval-local-v1", "authorized_local_tfidf"
            ),
        )


if __name__ == "__main__":
    unittest.main()
