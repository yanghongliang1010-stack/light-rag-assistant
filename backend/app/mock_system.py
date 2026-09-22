# =============================================================================
# QA Core 模块说明：backend/app/mock_system.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""仅供开发/测试使用的本地 Mock 业务系统。

该模块只读取仓库内已标注为 ``public-synthetic`` 的静态夹具。它的接口
刻意与受控 ToolRegistry 所需的最小读取能力一致：商品/订单、指标、授权
知识库和三个业务域快照。不会创建数据库连接、访问网络或写入业务数据。
"""

from __future__ import annotations

import csv
import json
import os
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Mapping

from app.authorized_rag import (
    AuthorizedDocument,
    AuthorizedRagService,
    PublishedKnowledgeBase,
)
from app.commerce import CommerceStore
from app.domain_snapshots import (
    EXPENSE_SNAPSHOT_CONTRACT,
    LEAD_SNAPSHOT_CONTRACT,
    REFUND_SNAPSHOT_CONTRACT,
    DomainSnapshotResult,
    SnapshotContract,
)
from app.product_performance import (
    ProductPerformanceSnapshot,
    ProductPerformanceSnapshotService,
)
from app.structured_metrics import (
    MetricName,
    MetricQueryPlan,
    MetricQueryResult,
    StructuredMetricError,
    plan_structured_metric_question,
)

MOCK_SYSTEM_CONTRACT_VERSION = "agent-tool-mock-system-v1"
MOCK_DATA_VERSION_ID = "mock-public-synthetic-2026-01"
MOCK_DATA_VERSION_KEY = "public-synthetic-2026-01-v1"
MOCK_RETAIL_SOURCE_SYSTEM = "mock-public-synthetic-retail"
MOCK_ENVIRONMENTS = frozenset({"dev", "test"})
PILOT_MOCK_TOOLS_ENVIRONMENT = "pilot"

_ROOT = Path(__file__).resolve().parents[1]
_DATA_ROOT = _ROOT / "data"
_EXAMPLES_ROOT = _DATA_ROOT / "examples"
_RETAIL_FIXTURE = _EXAMPLES_ROOT / "qa_core_minimal_public_example.json"
_FINANCE_FIXTURE = _EXAMPLES_ROOT / "qa_core_finance_expenses_public_synthetic.csv"
_CRM_FIXTURE = _EXAMPLES_ROOT / "qa_core_crm_leads_public_synthetic.csv"
_REFUND_FIXTURE = _EXAMPLES_ROOT / "qa_core_refunds_public_synthetic.csv"
_PRODUCT_PERFORMANCE_FIXTURE = _EXAMPLES_ROOT / "qa_core_product_performance_public_synthetic.json"


@dataclass(frozen=True)
class MockMetricQueryService:
    """内存聚合的白名单指标服务，行为与正式受控服务保持一致。"""

    source_system: str
    allowed_metrics: frozenset[MetricName]
    values_by_metric: Mapping[MetricName, Mapping[date, Decimal | None]]
    coverage_start: date
    coverage_end: date
    data_version_id: str = MOCK_DATA_VERSION_ID
    data_version_key: str = MOCK_DATA_VERSION_KEY
    currency: str | None = "CNY"

    def execute_question(self, question: str) -> MetricQueryResult:
        return self.execute(
            plan_structured_metric_question(question, source_system=self.source_system)
        )

    def execute(self, plan: MetricQueryPlan) -> MetricQueryResult:
        if plan.source_system != self.source_system:
            raise StructuredMetricError("SOURCE_SYSTEM_NOT_ALLOWED")
        if plan.metric not in self.allowed_metrics:
            raise StructuredMetricError("METRIC_NOT_ALLOWLISTED")
        if any(
            business_date < self.coverage_start or business_date > self.coverage_end
            for business_date in plan.business_dates
        ):
            raise StructuredMetricError("MISSING_PUBLISHED_DATA_FOR_DATE")
        values = self.values_by_metric[plan.metric]
        return MetricQueryResult(
            plan=plan,
            data_version_id=self.data_version_id,
            data_version_key=self.data_version_key,
            values_by_date=tuple(
                (business_date, values.get(business_date, _missing_metric_value(plan.metric)))
                for business_date in plan.business_dates
            ),
            currency=self.currency,
        )


@dataclass(frozen=True)
class MockSnapshotService:
    """按现有快照合同返回内存中的白名单字段。"""

    contract: SnapshotContract
    records: Mapping[str, Mapping[str, object]]
    data_version_id: str = MOCK_DATA_VERSION_ID
    data_version_key: str = MOCK_DATA_VERSION_KEY

    def lookup(self, source_id: str) -> DomainSnapshotResult | None:
        record = self.records.get(source_id.strip().upper())
        if record is None:
            return None
        return DomainSnapshotResult(
            kind_label=self.contract.kind_label,
            data_version_id=self.data_version_id,
            data_version_key=self.data_version_key,
            source_system=self.contract.source_system,
            labeled_values=tuple(
                (label, _safe_snapshot_value(record.get(column_name)))
                for column_name, label in self.contract.field_labels
            ),
        )


@dataclass(frozen=True)
class MockDomainServices:
    """与 ``DomainRuntimeServices`` 同形的本地 Mock 依赖集合。"""

    finance_metrics: MockMetricQueryService
    crm_metrics: MockMetricQueryService
    snapshot_services: Mapping[str, MockSnapshotService]


@dataclass(frozen=True)
class MockSystemServices:
    """交给 API、固定图、Supervisor 与 Pi 工具注册表的单一 Mock 装配。"""

    commerce: CommerceStore
    retail_metrics: MockMetricQueryService
    authorized_rag: AuthorizedRagService
    domain_services: MockDomainServices
    product_performance: ProductPerformanceSnapshotService
    data_coverage: str
    contract_version: str = MOCK_SYSTEM_CONTRACT_VERSION


def mock_system_from_environment() -> MockSystemServices | None:
    """按显式开关装配 Mock；Pilot/未知环境一律拒绝，防止误接真实运行时。"""
    if not _flag_enabled(os.getenv("QA_CORE_MOCK_SYSTEM_ENABLED", "false")):
        return None
    environment = os.getenv("QA_CORE_ENV", "").strip().lower()
    if environment not in MOCK_ENVIRONMENTS:
        raise RuntimeError("MOCK_SYSTEM_ENVIRONMENT_FORBIDDEN")
    return build_mock_system_services()


def pilot_mock_tools_from_environment() -> MockSystemServices | None:
    """为已认证 Pilot 显式装配公开合成工具数据。

    这不是 Mock 体验模式：它保留 Pilot 的管理员认证、PostgreSQL 审计与
    Supervisor 运行时，只把业务工具的只读数据源替换为仓库内公开合成夹具。
    不复用 ``QA_CORE_MOCK_SYSTEM_ENABLED``，避免把 dev/test 体验身份带入 Pilot。
    """
    # 自动化测试必须不读取或继承 Pilot 私有配置，和 settings.load_dotenv 的
    # 测试边界保持一致。
    if _flag_enabled(os.getenv("QA_CORE_TESTING", "false")):
        return None
    if not _flag_enabled(os.getenv("QA_CORE_PILOT_MOCK_TOOLS_ENABLED", "false")):
        return None
    environment = os.getenv("QA_CORE_ENV", "").strip().lower()
    if environment != PILOT_MOCK_TOOLS_ENVIRONMENT:
        raise RuntimeError("PILOT_MOCK_TOOLS_ENVIRONMENT_REQUIRED")
    return build_mock_system_services()


def build_mock_system_services() -> MockSystemServices:
    """从版本控制的公开合成夹具构建一次全内存 Mock。"""
    retail = _load_retail_fixture()
    finance = _load_csv_fixture(_FINANCE_FIXTURE)
    crm = _load_csv_fixture(_CRM_FIXTURE)
    refunds = _load_csv_fixture(_REFUND_FIXTURE)
    product_performance = _load_product_performance_fixture()
    coverage_start, coverage_end = _coverage_from_metadata(retail)

    retail_metrics = MockMetricQueryService(
        source_system=MOCK_RETAIL_SOURCE_SYSTEM,
        allowed_metrics=frozenset(
            {
                MetricName.SALES_AMOUNT,
                MetricName.SALES_QUANTITY,
                MetricName.RECORDED_PROFIT,
                MetricName.RECORDED_PROFIT_RATE,
            }
        ),
        values_by_metric=_retail_metric_values(retail),
        coverage_start=coverage_start,
        coverage_end=coverage_end,
    )
    finance_dates = _date_bounds(finance, "applied_at")
    crm_dates = _date_bounds(crm, "created_at")
    finance_metrics = MockMetricQueryService(
        source_system=EXPENSE_SNAPSHOT_CONTRACT.source_system,
        allowed_metrics=frozenset({MetricName.EXPENSE_AMOUNT}),
        values_by_metric={
            MetricName.EXPENSE_AMOUNT: _amount_values(
                finance,
                date_column="applied_at",
                amount_column="recorded_expense_amount",
                accepted_statuses=frozenset({"已报销", "已入账"}),
                status_column="expense_status",
            )
        },
        coverage_start=finance_dates[0],
        coverage_end=finance_dates[1],
    )
    crm_metrics = MockMetricQueryService(
        source_system=LEAD_SNAPSHOT_CONTRACT.source_system,
        allowed_metrics=frozenset({MetricName.LEAD_COUNT, MetricName.PIPELINE_AMOUNT}),
        values_by_metric={
            MetricName.LEAD_COUNT: _count_values(
                crm,
                date_column="created_at",
                status_column="status",
                accepted_statuses=frozenset({"已确认", "跟进中"}),
            ),
            MetricName.PIPELINE_AMOUNT: _amount_values(
                crm,
                date_column="created_at",
                amount_column="pipeline_amount",
                accepted_statuses=frozenset({"已确认", "跟进中"}),
                status_column="status",
            ),
        },
        coverage_start=crm_dates[0],
        coverage_end=crm_dates[1],
    )
    snapshots = {
        "expense": MockSnapshotService(
            EXPENSE_SNAPSHOT_CONTRACT, _expense_snapshot_records(finance)
        ),
        "lead": MockSnapshotService(LEAD_SNAPSHOT_CONTRACT, _lead_snapshot_records(crm)),
        "refund": MockSnapshotService(REFUND_SNAPSHOT_CONTRACT, _refund_snapshot_records(refunds)),
    }
    return MockSystemServices(
        commerce=CommerceStore(_DATA_ROOT, catalog_source="bundled"),
        retail_metrics=retail_metrics,
        authorized_rag=_mock_authorized_rag(),
        domain_services=MockDomainServices(
            finance_metrics=finance_metrics,
            crm_metrics=crm_metrics,
            snapshot_services=snapshots,
        ),
        product_performance=product_performance,
        data_coverage=f"{coverage_start.isoformat()} 至 {coverage_end.isoformat()}",
    )


def _flag_enabled(value: str) -> bool:
    return value.strip().lower() == "true"


def _load_retail_fixture() -> Mapping[str, object]:
    try:
        raw = json.loads(_RETAIL_FIXTURE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError("MOCK_SYSTEM_FIXTURE_INVALID") from error
    if not isinstance(raw, dict) or not isinstance(raw.get("metadata"), dict):
        raise RuntimeError("MOCK_SYSTEM_FIXTURE_INVALID")
    details = raw.get("order_details")
    if not isinstance(details, list) or not all(isinstance(item, dict) for item in details):
        raise RuntimeError("MOCK_SYSTEM_FIXTURE_INVALID")
    return raw


def _load_product_performance_fixture() -> ProductPerformanceSnapshotService:
    """加载商品级公开合成聚合，不与零售总表混用或推断未提供字段。"""
    try:
        raw = json.loads(_PRODUCT_PERFORMANCE_FIXTURE.read_text(encoding="utf-8"))
        metadata = raw["metadata"]
        records = raw["product_performance"]
        date_start = date.fromisoformat(str(metadata["business_date_start"]))
        date_end = date.fromisoformat(str(metadata["business_date_end"]))
    except (KeyError, OSError, TypeError, ValueError, json.JSONDecodeError) as error:
        raise RuntimeError("MOCK_SYSTEM_FIXTURE_INVALID") from error
    if (
        not isinstance(records, list)
        or not records
        or date_start > date_end
        or metadata.get("contains_real_data") is not False
    ):
        raise RuntimeError("MOCK_SYSTEM_FIXTURE_INVALID")
    snapshots: dict[str, ProductPerformanceSnapshot] = {}
    for raw_record in records:
        if not isinstance(raw_record, dict):
            raise RuntimeError("MOCK_SYSTEM_FIXTURE_INVALID")
        product_id = str(raw_record.get("product_id", "")).strip().upper()
        quantity = raw_record.get("paid_sales_quantity")
        amount = raw_record.get("paid_sales_amount")
        impressions = raw_record.get("impressions")
        visits = raw_record.get("product_page_visits")
        add_to_cart = raw_record.get("add_to_cart_count")
        paid_orders = raw_record.get("paid_order_count")
        gross_profit = raw_record.get("gross_profit_amount")
        if (
            not product_id
            or product_id in snapshots
            or isinstance(quantity, bool)
            or not isinstance(quantity, int)
            or quantity < 0
            or isinstance(amount, bool)
            or any(
                isinstance(value, bool) or not isinstance(value, int) or value < 0
                for value in (impressions, visits, add_to_cart, paid_orders)
            )
            or not (impressions >= visits >= add_to_cart >= paid_orders)
        ):
            raise RuntimeError("MOCK_SYSTEM_FIXTURE_INVALID")
        try:
            normalized_amount = Decimal(str(amount))
        except Exception as error:
            raise RuntimeError("MOCK_SYSTEM_FIXTURE_INVALID") from error
        if not normalized_amount.is_finite() or normalized_amount < 0:
            raise RuntimeError("MOCK_SYSTEM_FIXTURE_INVALID")
        try:
            normalized_gross_profit = Decimal(str(gross_profit))
        except Exception as error:
            raise RuntimeError("MOCK_SYSTEM_FIXTURE_INVALID") from error
        if not normalized_gross_profit.is_finite() or normalized_gross_profit < 0:
            raise RuntimeError("MOCK_SYSTEM_FIXTURE_INVALID")
        snapshots[product_id] = ProductPerformanceSnapshot(
            product_id=product_id,
            business_date_start=date_start,
            business_date_end=date_end,
            paid_sales_quantity=quantity,
            paid_sales_amount=normalized_amount,
            impressions=impressions,
            product_page_visits=visits,
            add_to_cart_count=add_to_cart,
            paid_order_count=paid_orders,
            gross_profit_amount=normalized_gross_profit,
            data_version_id=MOCK_DATA_VERSION_ID,
            data_version_key=str(metadata["data_version"]),
            source_system="mock-public-synthetic-product-performance",
        )
    return ProductPerformanceSnapshotService(records=snapshots)


def _load_csv_fixture(path: Path) -> list[dict[str, str]]:
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except OSError as error:
        raise RuntimeError("MOCK_SYSTEM_FIXTURE_INVALID") from error
    if not rows or any(not all(value is not None for value in row.values()) for row in rows):
        raise RuntimeError("MOCK_SYSTEM_FIXTURE_INVALID")
    return rows


def _coverage_from_metadata(retail: Mapping[str, object]) -> tuple[date, date]:
    metadata = retail["metadata"]
    assert isinstance(metadata, dict)
    try:
        return (
            date.fromisoformat(str(metadata["business_date_start"])),
            date.fromisoformat(str(metadata["business_date_end"])),
        )
    except (KeyError, ValueError) as error:
        raise RuntimeError("MOCK_SYSTEM_FIXTURE_INVALID") from error


def _date_bounds(rows: list[Mapping[str, str]], column: str) -> tuple[date, date]:
    values = sorted(_business_date(row[column]) for row in rows)
    return values[0], values[-1]


def _retail_metric_values(
    retail: Mapping[str, object],
) -> Mapping[MetricName, Mapping[date, Decimal | None]]:
    details = retail["order_details"]
    assert isinstance(details, list)
    sales: defaultdict[date, Decimal] = defaultdict(Decimal)
    quantity: defaultdict[date, Decimal] = defaultdict(Decimal)
    profit: defaultdict[date, Decimal] = defaultdict(Decimal)
    for item in details:
        assert isinstance(item, dict)
        if str(item.get("order_status")) not in {"已完成", "已关闭"}:
            continue
        business_date = date.fromisoformat(str(item["business_date"]))
        sales[business_date] += _decimal(item["paid_sales"])
        quantity[business_date] += _decimal(item["quantity_paid"])
        profit[business_date] += _decimal(item["recorded_profit"])
    return {
        MetricName.SALES_AMOUNT: sales,
        MetricName.SALES_QUANTITY: quantity,
        MetricName.RECORDED_PROFIT: profit,
        MetricName.RECORDED_PROFIT_RATE: {
            business_date: None
            if sales[business_date] == 0
            else profit[business_date] / sales[business_date]
            for business_date in sales
        },
    }


def _amount_values(
    rows: list[Mapping[str, str]],
    *,
    date_column: str,
    amount_column: str,
    status_column: str,
    accepted_statuses: frozenset[str],
) -> Mapping[date, Decimal]:
    values: defaultdict[date, Decimal] = defaultdict(Decimal)
    for row in rows:
        if row[status_column] in accepted_statuses:
            values[_business_date(row[date_column])] += _decimal(row[amount_column])
    return values


def _count_values(
    rows: list[Mapping[str, str]],
    *,
    date_column: str,
    status_column: str,
    accepted_statuses: frozenset[str],
) -> Mapping[date, Decimal]:
    values: defaultdict[date, Decimal] = defaultdict(Decimal)
    for row in rows:
        if row[status_column] in accepted_statuses:
            values[_business_date(row[date_column])] += Decimal("1")
    return values


def _expense_snapshot_records(rows: list[Mapping[str, str]]) -> Mapping[str, Mapping[str, object]]:
    return {
        row["expense_id"].upper(): {
            "source_expense_id": row["expense_id"],
            "expense_category": row["expense_category"],
            "department_name": row["department_name"],
            "expense_status": row["expense_status"],
            "business_date": _business_date(row["applied_at"]),
            "recorded_expense_amount": _decimal(row["recorded_expense_amount"]),
        }
        for row in rows
    }


def _lead_snapshot_records(rows: list[Mapping[str, str]]) -> Mapping[str, Mapping[str, object]]:
    return {
        row["lead_id"].upper(): {
            "source_lead_id": row["lead_id"],
            "lead_stage": row["lead_stage"],
            "source_channel": row["source_channel"],
            "owner_region": row["owner_region"],
            "lead_status": row["status"],
            "business_date": _business_date(row["created_at"]),
            "pipeline_amount": _decimal(row["pipeline_amount"]),
        }
        for row in rows
    }


def _refund_snapshot_records(rows: list[Mapping[str, str]]) -> Mapping[str, Mapping[str, object]]:
    return {
        row["refund_id"].upper(): {
            "source_refund_id": row["refund_id"],
            "source_order_id": row["order_id"],
            "refund_status": row["refund_status"],
            "refund_reason_code": row["refund_reason_code"],
            "business_date": _business_date(row["applied_at"]),
            "refund_amount": _decimal(row["refund_amount"]),
        }
        for row in rows
    }


def _mock_authorized_rag() -> AuthorizedRagService:
    return AuthorizedRagService(
        PublishedKnowledgeBase(
            knowledge_base_version_id="mock-public-kb-2026-01",
            version_key="mock-public-kb-v1",
            retrieval_contract_version="retrieval-local-tfidf-v1",
            visibility_state="published",
            documents=(
                AuthorizedDocument(
                    document_version_id="mock-public-policy-v1",
                    source_name="公开合成运营规则",
                    text=(
                        "本知识库仅用于本地 Mock 验证，不包含真实客户、订单或运营规则。"
                        "当工具返回单据快照时，只能依据快照中的受控字段说明状态。"
                    ),
                ),
                AuthorizedDocument(
                    document_version_id="mock-public-finance-v1",
                    source_name="公开合成报销说明",
                    text=(
                        "公开合成报销夹具仅用于验证报销单号、状态、部门和金额字段的只读查询。"
                        "处理中的报销单不代表审批结论。"
                    ),
                ),
            ),
        )
    )


def _business_date(value: str) -> date:
    try:
        return date.fromisoformat(value[:10])
    except ValueError as error:
        raise RuntimeError("MOCK_SYSTEM_FIXTURE_INVALID") from error


def _decimal(value: object) -> Decimal:
    try:
        return Decimal(str(value))
    except Exception as error:
        raise RuntimeError("MOCK_SYSTEM_FIXTURE_INVALID") from error


def _missing_metric_value(metric: MetricName) -> Decimal | None:
    return None if metric is MetricName.RECORDED_PROFIT_RATE else Decimal("0")


def _safe_snapshot_value(value: object) -> object:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, ".2f")
    return value
