"""受控结构化指标查询。

本模块只把已解析的固定指标和日期传给 SQLAlchemy Core。它不接收 SQL、
表名或列名，也不调用模型来生成查询语句。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from app.import_models import data_version, import_batch, order_detail_fact
from app.query_versions import resolve_current_published_data_version
from app.runtime_reliability import create_runtime_engine


class StructuredMetricError(ValueError):
    """受控查询计划无法安全执行时的稳定错误。"""


class MetricName(str, Enum):
    SALES_AMOUNT = "sales_amount"
    SALES_QUANTITY = "sales_quantity"
    RECORDED_PROFIT = "recorded_profit"
    RECORDED_PROFIT_RATE = "recorded_profit_rate"


@dataclass(frozen=True)
class MetricQueryPlan:
    """只包含白名单指标、显式日期和受控数据源的查询计划。"""

    metric: MetricName
    business_dates: tuple[date, ...]
    source_system: str

    def __post_init__(self) -> None:
        if not isinstance(self.metric, MetricName):
            raise StructuredMetricError("METRIC_NOT_ALLOWLISTED")
        if not self.business_dates or len(self.business_dates) > 2:
            raise StructuredMetricError("DATE_SCOPE_NOT_SUPPORTED")
        if len(set(self.business_dates)) != len(self.business_dates):
            raise StructuredMetricError("DATE_SCOPE_NOT_SUPPORTED")
        if not self.source_system.strip():
            raise StructuredMetricError("SOURCE_SYSTEM_REQUIRED")


@dataclass(frozen=True)
class MetricQueryResult:
    """受控服务的确定性聚合结果与数据版本凭证。"""

    plan: MetricQueryPlan
    data_version_id: str
    data_version_key: str
    values_by_date: tuple[tuple[date, Decimal | None], ...]
    currency: str | None = None

    @property
    def evidence(self) -> "MetricEvidence":
        return MetricEvidence(
            metric=self.plan.metric.value,
            formula=METRIC_FORMULAS[self.plan.metric],
            business_dates=self.plan.business_dates,
            data_version_id=self.data_version_id,
            data_version_key=self.data_version_key,
            source_system=self.plan.source_system,
            status_filter="is_formal_sales_status=true",
            currency=self.currency,
        )


@dataclass(frozen=True)
class MetricEvidence:
    """可由 API 返回的受控指标凭证，不包含业务明细。"""

    metric: str
    formula: str
    business_dates: tuple[date, ...]
    data_version_id: str
    data_version_key: str
    source_system: str
    status_filter: str
    currency: str | None = None


DATE_PATTERN = re.compile(r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b")
SQL_MARKERS = (";", "--", "/*", "*/")
METRIC_FORMULAS = {
    MetricName.SALES_AMOUNT: "SUM(recorded_sales_amount) WHERE is_formal_sales_status=true",
    MetricName.SALES_QUANTITY: "SUM(item_quantity) WHERE is_formal_sales_status=true",
    MetricName.RECORDED_PROFIT: "SUM(recorded_profit_amount) WHERE is_formal_sales_status=true",
    MetricName.RECORDED_PROFIT_RATE: "SUM(recorded_profit_amount) / SUM(recorded_sales_amount) WHERE is_formal_sales_status=true",
}
METRIC_LABELS = {
    MetricName.SALES_AMOUNT: "销售额",
    MetricName.SALES_QUANTITY: "销量",
    MetricName.RECORDED_PROFIT: "记录利润",
    MetricName.RECORDED_PROFIT_RATE: "记录利润率",
}


def plan_structured_metric_question(question: str, *, source_system: str) -> MetricQueryPlan:
    """用确定性规则把一个窄范围问题编译为查询计划。

    目前仅支持销售额或销量的一日查询，以及两个明确业务日期的对比。日期
    和指标以外的自然语言不会进入数据库查询。
    """
    normalized = question.strip().lower()
    if not normalized:
        raise StructuredMetricError("QUESTION_REQUIRED")
    if any(marker in normalized for marker in SQL_MARKERS):
        raise StructuredMetricError("UNSAFE_QUERY_TEXT")

    metric_matches: list[MetricName] = []
    if "记录利润率" in normalized or "利润率" in normalized:
        metric_matches.append(MetricName.RECORDED_PROFIT_RATE)
    elif "记录利润" in normalized:
        metric_matches.append(MetricName.RECORDED_PROFIT)
    if "销售额" in normalized:
        metric_matches.append(MetricName.SALES_AMOUNT)
    if "销量" in normalized:
        metric_matches.append(MetricName.SALES_QUANTITY)
    if len(metric_matches) != 1:
        raise StructuredMetricError("METRIC_NOT_ALLOWLISTED")

    date_matches = DATE_PATTERN.findall(normalized)
    if not date_matches or len(date_matches) > 2:
        raise StructuredMetricError("DATE_SCOPE_NOT_SUPPORTED")
    try:
        business_dates = tuple(
            date.fromisoformat(value.replace("/", "-")) for value in date_matches
        )
    except ValueError as error:
        raise StructuredMetricError("DATE_SCOPE_NOT_SUPPORTED") from error

    return MetricQueryPlan(
        metric=metric_matches[0],
        business_dates=business_dates,
        source_system=source_system.strip(),
    )


class ControlledMetricQueryService:
    """执行固定的 SQLAlchemy Core 聚合，不提供通用查询接口。"""

    def __init__(self, engine: Engine, *, source_system: str) -> None:
        if not source_system.strip():
            raise ValueError("source_system 不能为空")
        self.engine = engine
        self.source_system = source_system.strip()

    def execute_question(self, question: str) -> MetricQueryResult:
        return self.execute(
            plan_structured_metric_question(question, source_system=self.source_system)
        )

    def execute(self, plan: MetricQueryPlan) -> MetricQueryResult:
        if plan.source_system != self.source_system:
            raise StructuredMetricError("SOURCE_SYSTEM_NOT_ALLOWED")
        current = resolve_current_published_data_version(
            self.engine, source_system=self.source_system
        )
        if current is None:
            raise StructuredMetricError("NO_PUBLISHED_DATA_VERSION")
        coverage_start = current["data_date_start"]
        coverage_end = current["data_date_end"]
        if any(
            business_date < coverage_start or business_date > coverage_end
            for business_date in plan.business_dates
        ):
            raise StructuredMetricError("MISSING_PUBLISHED_DATA_FOR_DATE")

        numerator_column = {
            MetricName.SALES_AMOUNT: order_detail_fact.c.recorded_sales_amount,
            MetricName.SALES_QUANTITY: order_detail_fact.c.item_quantity,
            MetricName.RECORDED_PROFIT: order_detail_fact.c.recorded_profit_amount,
            MetricName.RECORDED_PROFIT_RATE: order_detail_fact.c.recorded_profit_amount,
        }[plan.metric]
        denominator_column = (
            order_detail_fact.c.recorded_sales_amount
            if plan.metric == MetricName.RECORDED_PROFIT_RATE
            else None
        )
        columns = [
            order_detail_fact.c.business_date,
            func.coalesce(func.sum(numerator_column), 0).label("numerator"),
        ]
        if denominator_column is not None:
            columns.append(func.coalesce(func.sum(denominator_column), 0).label("denominator"))
        statement = (
            select(*columns)
            .where(
                order_detail_fact.c.data_version_id == current["data_version_id"],
                order_detail_fact.c.is_formal_sales_status.is_(True),
                order_detail_fact.c.business_date.in_(plan.business_dates),
            )
            .group_by(order_detail_fact.c.business_date)
            .order_by(order_detail_fact.c.business_date)
        )
        with self.engine.connect() as connection:
            rows = connection.execute(statement).all()
        observed = {row.business_date: _metric_value_from_row(row, plan.metric) for row in rows}
        values_by_date = tuple(
            (business_date, observed.get(business_date, _missing_date_value(plan.metric)))
            for business_date in plan.business_dates
        )
        return MetricQueryResult(
            plan=plan,
            data_version_id=str(current["data_version_id"]),
            data_version_key=str(current["version_key"]),
            values_by_date=values_by_date,
            currency=_published_source_currency(self.engine, str(current["data_version_id"])),
        )


def _published_source_currency(engine: Engine, data_version_id: str) -> str | None:
    """只读当前版本来源批次的币种声明；未声明时返回 None，不猜测。"""
    with engine.connect() as connection:
        currency = connection.execute(
            select(import_batch.c.currency)
            .select_from(
                data_version.join(
                    import_batch, data_version.c.origin_batch_id == import_batch.c.batch_id
                )
            )
            .where(data_version.c.data_version_id == data_version_id)
        ).scalar_one_or_none()
    if not isinstance(currency, str):
        return None
    normalized = currency.strip()
    return normalized or None


def _metric_value_from_row(row: object, metric: MetricName) -> Decimal | None:
    numerator = Decimal(str(row.numerator))  # type: ignore[attr-defined]
    if metric != MetricName.RECORDED_PROFIT_RATE:
        return numerator
    denominator = Decimal(str(row.denominator))  # type: ignore[attr-defined]
    return None if denominator == 0 else numerator / denominator


def _missing_date_value(metric: MetricName) -> Decimal | None:
    return None if metric == MetricName.RECORDED_PROFIT_RATE else Decimal("0")


def render_metric_query_result(result: MetricQueryResult) -> str:
    """用固定模板输出数值、对比、公式、日期和版本，不调用模型。"""
    metric = result.plan.metric
    values = result.values_by_date
    currency = result.currency
    entries = "；".join(
        f"{business_date.isoformat()} {_format_metric_value(metric, value, currency)}"
        for business_date, value in values
    )
    comparison = _render_comparison(metric, values, currency)
    date_scope = "、".join(
        business_date.isoformat() for business_date in result.plan.business_dates
    )
    parts = [
        f"{METRIC_LABELS[metric]}：{entries}。",
        comparison,
        f"公式：{METRIC_FORMULAS[metric]}。",
        f"业务日期：{date_scope}（自然日，两端包含）。",
        f"数据版本：{result.data_version_key}（{result.data_version_id}）；来源系统：{result.plan.source_system}。",
        "仅纳入已完成或已关闭对应的正式销售状态；当前结果不是实时数据。",
    ]
    return "".join(part for part in parts if part)


def _render_comparison(
    metric: MetricName,
    values: tuple[tuple[date, Decimal | None], ...],
    currency: str | None = None,
) -> str:
    if len(values) != 2:
        return ""
    baseline_date, baseline = values[0]
    current_date, current = values[1]
    if baseline is None or current is None:
        return (
            f"对比：{baseline_date.isoformat()} 与 {current_date.isoformat()}中至少一日的比例分母为 0，"
            "变化率不可计算。"
        )
    difference = current - baseline
    if metric == MetricName.RECORDED_PROFIT_RATE:
        return (
            f"对比：以 {baseline_date.isoformat()} 为基准，{current_date.isoformat()} 的变化为"
            f" {_format_percentage_points(difference)}。"
        )
    change_rate = None if baseline == 0 else difference / baseline
    change_text = "不可计算（对比日为 0）" if change_rate is None else _format_percent(change_rate)
    return (
        f"对比：以 {baseline_date.isoformat()} 为基准，{current_date.isoformat()} 的差值为"
        f" {_format_metric_value(metric, difference, currency)}，变化率为 {change_text}。"
    )


def _format_metric_value(
    metric: MetricName, value: Decimal | None, currency: str | None = None
) -> str:
    if value is None:
        return "不可计算（销售额为 0）"
    if metric == MetricName.RECORDED_PROFIT_RATE:
        return _format_percent(value)
    if metric == MetricName.SALES_QUANTITY:
        return f"{_round(value)} 件"
    if not currency:
        return _round(value)
    return f"{_round(value)} {currency}"


def _format_percent(value: Decimal) -> str:
    return f"{_round(value * Decimal('100'))}%"


def _format_percentage_points(value: Decimal) -> str:
    return f"{_round(value * Decimal('100'))} 个百分点"


def _round(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def service_from_environment() -> ControlledMetricQueryService | None:
    """仅在本机已显式配置数据库与受控数据源时启用正式指标链路。"""
    if os.getenv("QA_CORE_TESTING", "false").strip().lower() == "true":
        return None
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    source_system = os.getenv("QA_CORE_METRIC_SOURCE_SYSTEM", "").strip()
    if not database_url or not source_system:
        return None
    return ControlledMetricQueryService(
        create_runtime_engine(database_url), source_system=source_system
    )
