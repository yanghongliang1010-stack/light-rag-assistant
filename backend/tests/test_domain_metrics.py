# =============================================================================
# QA Core 模块说明：backend/tests/test_domain_metrics.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""阶段 14 多域指标：财务/CRM 指标白名单、跨域拒绝与近 N 天趋势回归。"""

from __future__ import annotations

import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

from app.auth_bootstrap import metadata
from app.import_models import (
    data_version,
    expense_detail_fact,
    import_batch,
    lead_pipeline_fact,
)
from app.structured_metrics import (
    CRM_METRIC_AGGREGATIONS,
    FINANCE_METRIC_AGGREGATIONS,
    ControlledMetricQueryService,
    MetricName,
    StructuredMetricError,
    plan_structured_metric_question,
    render_metric_query_result,
    render_trend_query_result,
)
from sqlalchemy import create_engine

SYSTEM_USER_ID = "00000000-0000-4000-8000-000000000099"
NOW = datetime(2026, 9, 10, tzinfo=UTC)


def _version_values(version_id: str, batch_id: str, state: str, now: datetime) -> dict:
    return {
        "data_version_id": version_id,
        "version_key": f"{state}-v-{version_id[:8]}",
        "origin_batch_id": batch_id,
        "schema_version": "qa-core-public-example-v1",
        "source_system": "",
        "session_mode": "NO_SESSION",
        "data_date_start": date(2026, 1, 14),
        "data_date_end": date(2026, 1, 16),
        "source_exported_at": None,
        "received_at": now,
        "visibility_state": state,
        "published_at": now if state == "published" else None,
        "retired_at": None,
        "rejection_reason_code": None,
        "created_at": now,
    }


class DomainMetricContractTests(unittest.TestCase):
    """解析层：域关键词 → 白名单指标，跨域/无日期拒绝。"""

    def test_finance_keywords_parse_to_expense_amount(self) -> None:
        plan = plan_structured_metric_question(
            "2026-01-15 的报销金额", source_system="public-synthetic-finance"
        )
        self.assertEqual(plan.metric, MetricName.EXPENSE_AMOUNT)
        self.assertEqual(plan.business_dates, (date(2026, 1, 15),))

    def test_crm_keywords_parse_to_lead_count_and_pipeline_amount(self) -> None:
        count_plan = plan_structured_metric_question(
            "比较 2026-01-14 与 2026-01-15 的线索数", source_system="public-synthetic-crm"
        )
        self.assertEqual(count_plan.metric, MetricName.LEAD_COUNT)
        amount_plan = plan_structured_metric_question(
            "2026-01-15 的商机金额", source_system="public-synthetic-crm"
        )
        self.assertEqual(amount_plan.metric, MetricName.PIPELINE_AMOUNT)

    def test_cross_domain_keyword_mix_is_rejected(self) -> None:
        with self.assertRaisesRegex(StructuredMetricError, "METRIC_NOT_ALLOWLISTED"):
            plan_structured_metric_question(
                "2026-01-15 的报销金额与销售额对比", source_system="public-synthetic"
            )

    def test_recent_range_question_expands_to_trend_dates(self) -> None:
        plan = plan_structured_metric_question(
            "截至 2026-01-16 近3天销售额趋势", source_system="public-synthetic"
        )
        self.assertEqual(plan.metric, MetricName.SALES_AMOUNT)
        self.assertEqual(
            plan.business_dates, (date(2026, 1, 14), date(2026, 1, 15), date(2026, 1, 16))
        )

    def test_trend_window_over_cap_is_rejected(self) -> None:
        with self.assertRaisesRegex(StructuredMetricError, "DATE_SCOPE_NOT_SUPPORTED"):
            plan_structured_metric_question(
                "截至 2026-01-31 近40天销售额趋势", source_system="public-synthetic"
            )

    def test_trend_without_explicit_end_date_is_rejected(self) -> None:
        with self.assertRaisesRegex(StructuredMetricError, "DATE_SCOPE_NOT_SUPPORTED"):
            plan_structured_metric_question("近7天销售额趋势", source_system="public-synthetic")


class FinanceMetricServiceTests(unittest.TestCase):
    """执行层：财务指标只允许报销金额；跨域指标拒绝而非 KeyError。"""

    def setUp(self) -> None:
        self.engine = create_engine("sqlite://")
        metadata.create_all(self.engine)
        self.source_system = "public-synthetic-finance"
        self._seed_finance()
        self.service = ControlledMetricQueryService(
            self.engine,
            source_system=self.source_system,
            aggregations=FINANCE_METRIC_AGGREGATIONS,
        )

    def _seed_finance(self) -> None:
        batch_id = str(uuid4())
        version_id = str(uuid4())
        now = NOW
        with self.engine.begin() as connection:
            connection.execute(
                import_batch.insert().values(
                    batch_id=batch_id,
                    submitted_by_user_id=SYSTEM_USER_ID,
                    batch_type="HISTORICAL_FULL",
                    source_system=self.source_system,
                    source_export_id="synthetic-finance-v1",
                    schema_version="qa-core-public-example-v1",
                    idempotency_key="synthetic-finance-key-v1",
                    received_at=now,
                    time_basis="business_date",
                    currency="CNY",
                    session_mode="NO_SESSION",
                    business_date_start=date(2026, 1, 14),
                    business_date_end=date(2026, 1, 16),
                    complete_snapshot=True,
                    authorization_scope_ref="public-synthetic-finance-v1",
                    created_at=now,
                    updated_at=now,
                )
            )
            connection.execute(
                data_version.insert().values(
                    {
                        **_version_values(version_id, batch_id, "published", now),
                        "source_system": self.source_system,
                        "version_key": "version-finance-v1",
                    }
                )
            )
            facts = [
                ("EXP-10001", date(2026, 1, 15), "差旅", "销售部", "已报销", "860.00"),
                ("EXP-10002", date(2026, 1, 15), "办公", "市场部", "处理中", "120.00"),
                ("EXP-10003", date(2026, 1, 16), "差旅", "销售部", "已入账", "540.00"),
            ]
            for expense_id, business_date, category, department, status, amount in facts:
                connection.execute(
                    expense_detail_fact.insert().values(
                        expense_detail_fact_id=str(uuid4()),
                        data_version_id=version_id,
                        source_expense_id=expense_id,
                        expense_category=category,
                        department_name=department,
                        expense_status=status,
                        is_formal_expense_status=status in ("已报销", "已入账"),
                        applied_at_local=datetime(2026, 1, business_date.day, 9, 30, 0),
                        business_date=business_date,
                        recorded_expense_amount=Decimal(amount),
                        created_at=now,
                    )
                )

    def test_expense_amount_sums_only_formal_rows_with_currency(self) -> None:
        result = self.service.execute_question("2026-01-15 的报销金额")
        self.assertEqual(result.data_version_key, "version-finance-v1")
        self.assertEqual(result.values_by_date, ((date(2026, 1, 15), Decimal("860.00")),))
        self.assertEqual(result.currency, "CNY")
        self.assertEqual(result.evidence.status_filter, "is_formal_expense_status=true")

    def test_cross_domain_metric_on_finance_service_is_allowlisted_away(self) -> None:
        with self.assertRaisesRegex(StructuredMetricError, "METRIC_NOT_ALLOWLISTED"):
            self.service.execute_question("2026-01-15 的销售额")


class CrmMetricServiceTests(unittest.TestCase):
    """执行层：线索计数与商机金额口径分离；计数渲染带单位。"""

    def setUp(self) -> None:
        self.engine = create_engine("sqlite://")
        metadata.create_all(self.engine)
        self.source_system = "public-synthetic-crm"
        self._seed_crm()
        self.service = ControlledMetricQueryService(
            self.engine,
            source_system=self.source_system,
            aggregations=CRM_METRIC_AGGREGATIONS,
        )

    def _seed_crm(self) -> None:
        batch_id = str(uuid4())
        version_id = str(uuid4())
        now = NOW
        with self.engine.begin() as connection:
            connection.execute(
                import_batch.insert().values(
                    batch_id=batch_id,
                    submitted_by_user_id=SYSTEM_USER_ID,
                    batch_type="HISTORICAL_FULL",
                    source_system=self.source_system,
                    source_export_id="synthetic-crm-v1",
                    schema_version="qa-core-public-example-v1",
                    idempotency_key="synthetic-crm-key-v1",
                    received_at=now,
                    time_basis="business_date",
                    currency="CNY",
                    session_mode="NO_SESSION",
                    business_date_start=date(2026, 1, 14),
                    business_date_end=date(2026, 1, 16),
                    complete_snapshot=True,
                    authorization_scope_ref="public-synthetic-crm-v1",
                    created_at=now,
                    updated_at=now,
                )
            )
            connection.execute(
                data_version.insert().values(
                    {
                        **_version_values(version_id, batch_id, "published", now),
                        "source_system": self.source_system,
                        "version_key": "version-crm-v1",
                    }
                )
            )
            rows = [
                ("LEAD-10001", "商机", "官网", "华东", "已确认", "2026-01-15", "25000.00"),
                ("LEAD-10002", "商机", "展会", "华南", "已确认", "2026-01-15", "18000.00"),
                ("LEAD-10003", "线索", "广告", "华东", "跟进中", "2026-01-15", "0.00"),
                ("LEAD-10004", "商机", "官网", "华东", "无效", "2026-01-15", "9000.00"),
                ("LEAD-10005", "商机", "官网", "华东", "已确认", "2026-01-16", "12000.00"),
            ]
            for lead_id, stage, channel, region, status, created, amount in rows:
                created_date = date.fromisoformat(created)
                connection.execute(
                    lead_pipeline_fact.insert().values(
                        lead_pipeline_fact_id=str(uuid4()),
                        data_version_id=version_id,
                        source_lead_id=lead_id,
                        lead_stage=stage,
                        source_channel=channel,
                        owner_region=region,
                        lead_status=status,
                        is_formal_lead_status=status in ("跟进中", "已确认"),
                        created_at_local=datetime(2026, 1, created_date.day, 10, 0, 0),
                        business_date=created_date,
                        pipeline_amount=Decimal(amount),
                        created_at=now,
                    )
                )

    def test_lead_count_counts_formal_rows_only(self) -> None:
        result = self.service.execute_question("2026-01-15 的线索数")
        self.assertEqual(result.values_by_date, ((date(2026, 1, 15), Decimal("3")),))
        self.assertIn("3.00 个", render_metric_query_result(result))

    def test_pipeline_amount_sums_only_formal_rows(self) -> None:
        result = self.service.execute_question("2026-01-15 的商机金额")
        self.assertEqual(result.values_by_date, ((date(2026, 1, 15), Decimal("43000.00")),))
        self.assertEqual(result.currency, "CNY")


class TrendMetricServiceTests(unittest.TestCase):
    """近 N 天趋势在零售服务上的执行与固定模板渲染。"""

    def setUp(self) -> None:
        from app.structured_metrics import RETAIL_METRIC_AGGREGATIONS

        self.engine = create_engine("sqlite://")
        metadata.create_all(self.engine)
        from app.import_models import order_detail_fact, product

        now = NOW
        batch_id = str(uuid4())
        version_id = str(uuid4())
        product_key = str(uuid4())
        with self.engine.begin() as connection:
            connection.execute(
                import_batch.insert().values(
                    batch_id=batch_id,
                    submitted_by_user_id=SYSTEM_USER_ID,
                    batch_type="HISTORICAL_FULL",
                    source_system="public-synthetic",
                    source_export_id="synthetic-trend-v1",
                    schema_version="qa-core-public-example-v1",
                    idempotency_key="synthetic-trend-key-v1",
                    received_at=now,
                    time_basis="business_date",
                    currency=None,
                    session_mode="NO_SESSION",
                    business_date_start=date(2026, 1, 14),
                    business_date_end=date(2026, 1, 16),
                    complete_snapshot=True,
                    authorization_scope_ref="public-synthetic-v1",
                    created_at=now,
                    updated_at=now,
                )
            )
            connection.execute(
                data_version.insert().values(
                    {
                        **_version_values(version_id, batch_id, "published", now),
                        "source_system": "public-synthetic",
                        "version_key": "version-trend-v1",
                    }
                )
            )
            connection.execute(
                product.insert().values(
                    product_key=product_key,
                    source_system="public-synthetic",
                    source_product_id="SYN-T001",
                    created_at=now,
                    retired_at=None,
                )
            )
            for day, amount in ((14, "100.00"), (15, "150.00"), (16, "120.00")):
                connection.execute(
                    order_detail_fact.insert().values(
                        order_detail_fact_id=str(uuid4()),
                        data_version_id=version_id,
                        source_order_detail_id=f"SYN-TD{day:03d}",
                        source_order_id=f"SYN-TO{day:03d}",
                        product_key=product_key,
                        ordered_at_local=datetime(2026, 1, day, 10, 0, 0),
                        business_date=date(2026, 1, day),
                        order_status="已完成",
                        is_formal_sales_status=True,
                        item_quantity=1,
                        original_unit_price=Decimal(amount),
                        gross_sales_amount=Decimal(amount),
                        discount_amount=Decimal("0"),
                        recorded_sales_amount=Decimal(amount),
                        recorded_profit_amount=Decimal("50.00"),
                        created_at=now,
                    )
                )
        self.service = ControlledMetricQueryService(
            self.engine, source_system="public-synthetic", aggregations=RETAIL_METRIC_AGGREGATIONS
        )

    def test_three_day_sales_trend_returns_per_date_values(self) -> None:
        result = self.service.execute_question("截至 2026-01-16 近3天销售额趋势")
        self.assertEqual(len(result.values_by_date), 3)
        self.assertEqual(result.values_by_date[0], (date(2026, 1, 14), Decimal("100.00")))
        self.assertEqual(result.values_by_date[-1], (date(2026, 1, 16), Decimal("120.00")))

    def test_trend_render_lists_days_and_first_last_delta(self) -> None:
        result = self.service.execute_question("截至 2026-01-16 近3天销售额趋势")
        body = render_trend_query_result(result)
        self.assertIn("近 3 天趋势", body)
        self.assertIn("2026-01-14", body)
        self.assertIn("2026-01-16", body)
        self.assertIn("整体变化率为 20.00%", body)
        self.assertIn("不是实时数据", body)


if __name__ == "__main__":
    unittest.main()
