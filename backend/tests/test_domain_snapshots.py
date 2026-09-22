# =============================================================================
# QA Core 模块说明：backend/tests/test_domain_snapshots.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""阶段 14 域受控单据快照：白名单字段、编号命中/未命中与工具合同回归。"""

from __future__ import annotations

import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

from app.auth_bootstrap import metadata
from app.domain_snapshots import (
    EXPENSE_SNAPSHOT_CONTRACT,
    LEAD_SNAPSHOT_CONTRACT,
    REFUND_SNAPSHOT_CONTRACT,
    DomainSnapshotService,
    render_snapshot_result,
)
from app.import_models import (
    data_version,
    expense_detail_fact,
    import_batch,
    lead_pipeline_fact,
    refund_detail_fact,
)
from app.structured_metrics import StructuredMetricError
from app.tool_registry import (
    ToolAccessContext,
    create_read_only_tool_registry,
)
from sqlalchemy import create_engine

SYSTEM_USER_ID = "00000000-0000-4000-8000-000000000099"
NOW = datetime(2026, 9, 10, tzinfo=UTC)


def _publish_domain_fixture(connection, source_system: str, now: datetime) -> tuple[str, str]:
    batch_id, version_id = str(uuid4()), str(uuid4())
    connection.execute(
        import_batch.insert().values(
            batch_id=batch_id,
            submitted_by_user_id=SYSTEM_USER_ID,
            batch_type="HISTORICAL_FULL",
            source_system=source_system,
            source_export_id=f"synthetic-{source_system}-v1",
            schema_version="qa-core-public-example-v1",
            idempotency_key=f"key-{source_system}-v1",
            received_at=now,
            time_basis="business_date",
            currency="CNY",
            session_mode="NO_SESSION",
            business_date_start=date(2026, 1, 14),
            business_date_end=date(2026, 1, 16),
            complete_snapshot=True,
            authorization_scope_ref="public-domain-test-v1",
            created_at=now,
            updated_at=now,
        )
    )
    connection.execute(
        data_version.insert().values(
            data_version_id=version_id,
            version_key=f"version-{source_system}",
            origin_batch_id=batch_id,
            schema_version="qa-core-public-example-v1",
            source_system=source_system,
            session_mode="NO_SESSION",
            data_date_start=date(2026, 1, 14),
            data_date_end=date(2026, 1, 16),
            source_exported_at=None,
            received_at=now,
            visibility_state="published",
            published_at=now,
            retired_at=None,
            rejection_reason_code=None,
            created_at=now,
        )
    )
    return batch_id, version_id


class DomainSnapshotServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite://")
        metadata.create_all(self.engine)
        now = NOW
        with self.engine.begin() as connection:
            _, finance_version = _publish_domain_fixture(
                connection, "public-synthetic-finance", now
            )
            connection.execute(
                expense_detail_fact.insert().values(
                    expense_detail_fact_id=str(uuid4()),
                    data_version_id=finance_version,
                    source_expense_id="EXP-10001",
                    expense_category="差旅",
                    department_name="销售部",
                    expense_status="已报销",
                    is_formal_expense_status=True,
                    applied_at_local=datetime(2026, 1, 15, 9, 30, 0),
                    business_date=date(2026, 1, 15),
                    recorded_expense_amount=Decimal("860.00"),
                    created_at=now,
                )
            )
            _, crm_version = _publish_domain_fixture(connection, "public-synthetic-crm", now)
            connection.execute(
                lead_pipeline_fact.insert().values(
                    lead_pipeline_fact_id=str(uuid4()),
                    data_version_id=crm_version,
                    source_lead_id="LEAD-10001",
                    lead_stage="商机",
                    source_channel="官网",
                    owner_region="华东",
                    lead_status="已确认",
                    is_formal_lead_status=True,
                    created_at_local=datetime(2026, 1, 15, 10, 0, 0),
                    business_date=date(2026, 1, 15),
                    pipeline_amount=Decimal("25000.00"),
                    created_at=now,
                )
            )
            _, refund_version = _publish_domain_fixture(connection, "public-synthetic-refund", now)
            connection.execute(
                refund_detail_fact.insert().values(
                    refund_detail_fact_id=str(uuid4()),
                    data_version_id=refund_version,
                    source_refund_id="RFD-10001",
                    source_order_id="ORD-10001",
                    refund_status="退款完成",
                    refund_reason_code="七天无理由",
                    applied_at_local=datetime(2026, 1, 15, 10, 0, 0),
                    business_date=date(2026, 1, 15),
                    refund_amount=Decimal("110.00"),
                    created_at=now,
                )
            )

    def _service(self, contract) -> DomainSnapshotService:
        return DomainSnapshotService(self.engine, contract=contract)

    def test_expense_snapshot_returns_whitelisted_fields_in_contract_order(self) -> None:
        result = self._service(EXPENSE_SNAPSHOT_CONTRACT).lookup("EXP-10001")
        self.assertIsNotNone(result)
        assert result is not None
        labels = [label for label, _ in result.labeled_values]
        self.assertEqual(
            labels,
            ["报销单号", "类别", "部门", "状态", "业务日期", "报销金额"],
        )
        values = dict(result.labeled_values)
        self.assertEqual(values["报销单号"], "EXP-10001")
        self.assertEqual(values["报销金额"], Decimal("860.00"))
        self.assertEqual(values["业务日期"], "2026-01-15")

    def test_snapshot_miss_returns_none_without_fabrication(self) -> None:
        self.assertIsNone(self._service(LEAD_SNAPSHOT_CONTRACT).lookup("LEAD-99999"))

    def test_missing_published_version_raises_controlled_error(self) -> None:
        engine = create_engine("sqlite://")
        metadata.create_all(engine)
        service = DomainSnapshotService(engine, contract=REFUND_SNAPSHOT_CONTRACT)
        with self.assertRaisesRegex(StructuredMetricError, "NO_PUBLISHED_DATA_VERSION"):
            service.lookup("RFD-10001")

    def test_render_uses_fixed_template_with_version_proof(self) -> None:
        result = self._service(REFUND_SNAPSHOT_CONTRACT).lookup("RFD-10001")
        assert result is not None
        body = render_snapshot_result(result)
        self.assertIn("退款单快照", body)
        self.assertIn("退款单号=RFD-10001", body)
        self.assertIn("version-public-synthetic-refund", body)
        self.assertIn("仅返回受控字段", body)

    def test_registry_snapshot_tools_execute_against_published_domain(self) -> None:
        services = {
            "expense": self._service(EXPENSE_SNAPSHOT_CONTRACT),
            "lead": self._service(LEAD_SNAPSHOT_CONTRACT),
            "refund": self._service(REFUND_SNAPSHOT_CONTRACT),
        }
        registry = create_read_only_tool_registry(
            commerce=None,  # type: ignore[arg-type]
            structured_metrics=None,
            authorized_rag=None,
            snapshot_services=services,
        )
        context = ToolAccessContext(actor_role="owner")
        hit = registry.execute("get_expense_snapshot", {"expense_id": "EXP-10001"}, context=context)
        self.assertTrue(hit.success)
        self.assertEqual(hit.data["kind_label"], "报销单")
        self.assertEqual(hit.data["data_version_key"], "version-public-synthetic-finance")
        miss = registry.execute("get_refund_snapshot", {"refund_id": "RFD-99999"}, context=context)
        self.assertFalse(miss.success)
        self.assertEqual(miss.error_code, "REFUND_NOT_FOUND")

    def test_registry_domain_metric_tools_are_not_available_without_services(self) -> None:
        registry = create_read_only_tool_registry(
            commerce=None,  # type: ignore[arg-type]
            structured_metrics=None,
            authorized_rag=None,
        )
        context = ToolAccessContext(actor_role="owner")
        result = registry.execute(
            "query_finance_metric",
            {"metric": "expense_amount", "business_dates": ["2026-01-15"]},
            context=context,
        )
        self.assertFalse(result.success)
        self.assertEqual(result.error_code, "TOOL_NOT_AVAILABLE")


if __name__ == "__main__":
    unittest.main()
