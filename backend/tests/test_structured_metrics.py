# =============================================================================
# QA Core 模块说明：backend/tests/test_structured_metrics.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""公开合成数据上的受控结构化指标查询回归。"""

from __future__ import annotations

import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

from app.auth_bootstrap import metadata
from app.import_models import data_version, import_batch, order_detail_fact, product
from app.structured_metrics import (
    ControlledMetricQueryService,
    MetricName,
    MetricQueryPlan,
    StructuredMetricError,
    plan_structured_metric_question,
    render_metric_query_result,
)
from sqlalchemy import create_engine


class ControlledMetricQueryServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite://")
        metadata.create_all(self.engine)
        self.source_system = "public-synthetic"
        self.published_version_id = str(uuid4())
        self.candidate_version_id = str(uuid4())
        self._seed_versions_and_facts()
        self.service = ControlledMetricQueryService(self.engine, source_system=self.source_system)

    def test_sales_amount_plan_is_executed_with_fixed_fields_and_dates(self) -> None:
        result = self.service.execute_question("比较 2026-01-14 与 2026-01-15 的销售额")

        self.assertEqual(result.plan.metric, MetricName.SALES_AMOUNT)
        self.assertEqual(result.data_version_id, self.published_version_id)
        self.assertEqual(
            result.values_by_date,
            ((date(2026, 1, 14), Decimal("190.00")), (date(2026, 1, 15), Decimal("135.00"))),
        )

    def test_sales_quantity_uses_quantity_column_not_order_count(self) -> None:
        result = self.service.execute_question("比较 2026/01/14 与 2026/01/15 的销量")

        self.assertEqual(
            result.values_by_date,
            ((date(2026, 1, 14), Decimal("3")), (date(2026, 1, 15), Decimal("4"))),
        )

    def test_recorded_profit_uses_only_formal_sales_profit_amount(self) -> None:
        result = self.service.execute_question("比较 2026-01-14 与 2026-01-15 的记录利润")

        self.assertEqual(result.plan.metric, MetricName.RECORDED_PROFIT)
        self.assertEqual(
            result.values_by_date,
            ((date(2026, 1, 14), Decimal("86.00")), (date(2026, 1, 15), Decimal("67.25"))),
        )

    def test_amount_answer_returns_deterministic_difference_formula_dates_and_version(self) -> None:
        result = self.service.execute_question("比较 2026-01-14 与 2026-01-15 的销售额")
        answer = render_metric_query_result(result)

        self.assertIn("差值为 -55.00，变化率", answer)
        self.assertIn("变化率为 -28.95%", answer)
        self.assertIn("SUM(recorded_sales_amount) WHERE is_formal_sales_status=true", answer)
        self.assertIn("业务日期：2026-01-14、2026-01-15", answer)
        self.assertIn(self.published_version_id, answer)
        self.assertEqual(result.evidence.data_version_key, f"version-{self.published_version_id}")

    def test_recorded_profit_rate_uses_aggregate_numerator_and_denominator(self) -> None:
        result = self.service.execute_question("比较 2026-01-14 与 2026-01-15 的记录利润率")
        answer = render_metric_query_result(result)

        self.assertEqual(result.plan.metric, MetricName.RECORDED_PROFIT_RATE)
        self.assertEqual(result.values_by_date[0][1], Decimal("86.00") / Decimal("190.00"))
        self.assertEqual(result.values_by_date[1][1], Decimal("67.25") / Decimal("135.00"))
        self.assertIn("公式：SUM(recorded_profit_amount) / SUM(recorded_sales_amount)", answer)
        self.assertIn("变化为 4.55 个百分点", answer)

    def test_rate_with_a_real_zero_denominator_is_explicitly_not_calculable(self) -> None:
        result = self.service.execute_question("查询 2026-01-16 的记录利润率")

        self.assertEqual(result.values_by_date, ((date(2026, 1, 16), None),))
        self.assertIn("不可计算（销售额为 0）", render_metric_query_result(result))

    def test_comparison_with_zero_baseline_keeps_difference_but_refuses_change_rate(self) -> None:
        result = self.service.execute_question("比较 2026-01-16 与 2026-01-15 的销售额")
        answer = render_metric_query_result(result)

        self.assertIn("差值为 135.00，变化率", answer)
        self.assertIn("变化率为 不可计算（对比日为 0）", answer)

    def test_published_source_currency_declaration_flows_into_evidence_and_render(self) -> None:
        with self.engine.begin() as connection:
            connection.execute(
                import_batch.update()
                .where(import_batch.c.batch_id == self.published_batch_id)
                .values(currency="GBP")
            )
        result = self.service.execute_question("比较 2026-01-14 与 2026-01-15 的销售额")
        answer = render_metric_query_result(result)

        self.assertEqual(result.currency, "GBP")
        self.assertEqual(result.evidence.currency, "GBP")
        self.assertIn("190.00 GBP", answer)
        self.assertIn("差值为 -55.00 GBP，变化率", answer)

    def test_undocumented_source_has_no_currency_and_no_hardcoded_unit(self) -> None:
        result = self.service.execute_question("比较 2026-01-14 与 2026-01-15 的销售额")
        answer = render_metric_query_result(result)

        self.assertIsNone(result.currency)
        self.assertIsNone(result.evidence.currency)
        self.assertNotIn("元", answer)
        self.assertIn("差值为 -55.00，变化率", answer)

    def test_date_outside_the_published_coverage_is_rejected_not_treated_as_zero(self) -> None:
        with self.assertRaisesRegex(StructuredMetricError, "MISSING_PUBLISHED_DATA_FOR_DATE"):
            self.service.execute_question("查询 2026-01-17 的记录利润率")

    def test_candidate_version_facts_are_never_used(self) -> None:
        result = self.service.execute_question("查询 2026-01-14 的销售额")

        self.assertEqual(result.data_version_id, self.published_version_id)
        self.assertEqual(result.values_by_date, ((date(2026, 1, 14), Decimal("190.00")),))

    def test_missing_published_version_is_rejected_without_a_fallback(self) -> None:
        empty_engine = create_engine("sqlite://")
        metadata.create_all(empty_engine)
        service = ControlledMetricQueryService(empty_engine, source_system=self.source_system)

        with self.assertRaisesRegex(StructuredMetricError, "NO_PUBLISHED_DATA_VERSION"):
            service.execute_question("查询 2026-01-14 的销售额")

    def test_unapproved_metric_and_unsafe_query_text_are_rejected(self) -> None:
        with self.assertRaisesRegex(StructuredMetricError, "METRIC_NOT_ALLOWLISTED"):
            plan_structured_metric_question(
                "查询 2026-01-14 的退款率", source_system=self.source_system
            )
        with self.assertRaisesRegex(StructuredMetricError, "UNSAFE_QUERY_TEXT"):
            plan_structured_metric_question(
                "查询 2026-01-14 的销售额; DROP TABLE order_detail_fact",
                source_system=self.source_system,
            )
        with self.assertRaisesRegex(StructuredMetricError, "METRIC_NOT_ALLOWLISTED"):
            MetricQueryPlan(
                metric="sales_amount",  # type: ignore[arg-type]
                business_dates=(date(2026, 1, 14),),
                source_system=self.source_system,
            )

    def _seed_versions_and_facts(self) -> None:
        now = datetime(2026, 8, 24, tzinfo=UTC)
        published_batch_id = str(uuid4())
        candidate_batch_id = str(uuid4())
        self.published_batch_id = published_batch_id
        product_key = str(uuid4())
        with self.engine.begin() as connection:
            connection.execute(
                product.insert().values(
                    product_key=product_key,
                    source_system=self.source_system,
                    source_product_id="SYN-P001",
                    created_at=now,
                    retired_at=None,
                )
            )
            connection.execute(
                import_batch.insert(),
                [
                    {
                        "batch_id": published_batch_id,
                        "submitted_by_user_id": "00000000-0000-4000-8000-000000000099",
                        "batch_type": "HISTORICAL_FULL",
                        "source_system": self.source_system,
                        "source_export_id": "synthetic-export-v1",
                        "schema_version": "qa-core-public-example-v1",
                        "idempotency_key": "synthetic-key-v1",
                        "received_at": now,
                        "time_basis": "business_date",
                        "currency": None,
                        "session_mode": "NO_SESSION",
                        "business_date_start": date(2026, 1, 14),
                        "business_date_end": date(2026, 1, 16),
                        "complete_snapshot": True,
                        "authorization_scope_ref": "public-synthetic-v1",
                        "created_at": now,
                        "updated_at": now,
                    },
                    {
                        "batch_id": candidate_batch_id,
                        "submitted_by_user_id": "00000000-0000-4000-8000-000000000099",
                        "batch_type": "HISTORICAL_FULL",
                        "source_system": self.source_system,
                        "source_export_id": "synthetic-export-v1",
                        "schema_version": "qa-core-public-example-v1",
                        "idempotency_key": "synthetic-key-v2",
                        "received_at": now,
                        "time_basis": "business_date",
                        "currency": None,
                        "session_mode": "NO_SESSION",
                        "business_date_start": date(2026, 1, 14),
                        "business_date_end": date(2026, 1, 16),
                        "complete_snapshot": True,
                        "authorization_scope_ref": "public-synthetic-v1",
                        "created_at": now,
                        "updated_at": now,
                    },
                ],
            )
            connection.execute(
                data_version.insert(),
                [
                    self._version_values(
                        self.published_version_id,
                        published_batch_id,
                        "published",
                        now,
                    ),
                    self._version_values(
                        self.candidate_version_id,
                        candidate_batch_id,
                        "candidate",
                        None,
                    ),
                ],
            )
            connection.execute(
                order_detail_fact.insert(),
                [
                    self._fact_values(
                        self.published_version_id,
                        product_key,
                        "SYN-L001",
                        date(2026, 1, 14),
                        2,
                        "110.00",
                        True,
                        "55.00",
                    ),
                    self._fact_values(
                        self.published_version_id,
                        product_key,
                        "SYN-L002",
                        date(2026, 1, 14),
                        1,
                        "80.00",
                        True,
                        "31.00",
                    ),
                    self._fact_values(
                        self.published_version_id,
                        product_key,
                        "SYN-L003",
                        date(2026, 1, 15),
                        4,
                        "135.00",
                        True,
                        "67.25",
                    ),
                    self._fact_values(
                        self.published_version_id,
                        product_key,
                        "SYN-L004",
                        date(2026, 1, 15),
                        8,
                        "800.00",
                        False,
                        "400.00",
                    ),
                    self._fact_values(
                        self.published_version_id,
                        product_key,
                        "SYN-L005",
                        date(2026, 1, 16),
                        0,
                        "0.00",
                        True,
                        "0.00",
                    ),
                    self._fact_values(
                        self.candidate_version_id,
                        product_key,
                        "SYN-C001",
                        date(2026, 1, 14),
                        99,
                        "9999.00",
                        True,
                        "999.00",
                    ),
                ],
            )

    def _version_values(
        self, version_id: str, batch_id: str, state: str, published_at: datetime | None
    ) -> dict[str, object]:
        now = datetime(2026, 8, 24, tzinfo=UTC)
        return {
            "data_version_id": version_id,
            "version_key": f"version-{version_id}",
            "origin_batch_id": batch_id,
            "schema_version": "qa-core-public-example-v1",
            "source_system": self.source_system,
            "session_mode": "NO_SESSION",
            "data_date_start": date(2026, 1, 14),
            "data_date_end": date(2026, 1, 16),
            "source_exported_at": None,
            "received_at": now,
            "visibility_state": state,
            "published_at": published_at,
            "retired_at": None,
            "rejection_reason_code": None,
            "created_at": now,
        }

    @staticmethod
    def _fact_values(
        version_id: str,
        product_key: str,
        source_detail_id: str,
        business_date: date,
        quantity: int,
        sales_amount: str,
        is_formal: bool,
        profit_amount: str,
    ) -> dict[str, object]:
        now = datetime(2026, 8, 24, tzinfo=UTC)
        return {
            "order_detail_fact_id": str(uuid4()),
            "data_version_id": version_id,
            "source_order_detail_id": source_detail_id,
            "source_order_id": source_detail_id.replace("L", "O"),
            "product_key": product_key,
            "ordered_at_local": datetime.combine(business_date, datetime.min.time()),
            "business_date": business_date,
            "order_status": "已完成" if is_formal else "已取消",
            "is_formal_sales_status": is_formal,
            "item_quantity": quantity,
            "original_unit_price": Decimal("60.00"),
            "gross_sales_amount": Decimal(sales_amount),
            "discount_amount": Decimal("0.00"),
            "recorded_sales_amount": Decimal(sales_amount),
            "recorded_profit_amount": Decimal(profit_amount),
            "created_at": now,
        }


if __name__ == "__main__":
    unittest.main()
