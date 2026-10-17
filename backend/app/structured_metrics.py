# =============================================================================
# QA Core 模块说明：backend/app/structured_metrics.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""受控结构化指标查询。

本模块只把已解析的固定指标和日期传给 SQLAlchemy Core。它不接收 SQL、
表名或列名，也不调用模型来生成查询语句。指标来源（事实表、正式状态列、
金额列、分母列）以白名单聚合字典给出；每个服务实例只允许它登记过的指标，
跨域查询一律拒绝为 METRIC_NOT_ALLOWLISTED。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from app.import_models import (
    data_version,
    expense_detail_fact,
    import_batch,
    lead_pipeline_fact,
    order_detail_fact,
)
from app.query_versions import resolve_current_published_data_version
from app.routing import EXPLICIT_DATE_PATTERN, TREND_RANGE_PATTERN
from app.runtime_reliability import create_runtime_engine

MAX_METRIC_DATE_SCOPE = 31


class StructuredMetricError(ValueError):
    """受控查询计划无法安全执行时的稳定错误。"""


class MetricName(str, Enum):
    SALES_AMOUNT = "sales_amount"
    SALES_QUANTITY = "sales_quantity"
    RECORDED_PROFIT = "recorded_profit"
    RECORDED_PROFIT_RATE = "recorded_profit_rate"
    # 阶段 14：财务报销金额 / CRM 线索与商机指标
    EXPENSE_AMOUNT = "expense_amount"
    LEAD_COUNT = "lead_count"
    PIPELINE_AMOUNT = "pipeline_amount"


@dataclass(frozen=True)
class MetricAggregation:
    """白名单聚合：事实表、正式状态列、求和列/计数、可选分母列。"""

    table: object
    status_column: str
    value_column: str | None = None
    count_rows: bool = False
    denominator_column: str | None = None
    unit: str | None = None  # 数量类指标的展示单位，金额与比率不填


RETAIL_METRIC_AGGREGATIONS: dict[MetricName, MetricAggregation] = {
    MetricName.SALES_AMOUNT: MetricAggregation(
        order_detail_fact, "is_formal_sales_status", value_column="recorded_sales_amount"
    ),
    MetricName.SALES_QUANTITY: MetricAggregation(
        order_detail_fact, "is_formal_sales_status", value_column="item_quantity", unit="件"
    ),
    MetricName.RECORDED_PROFIT: MetricAggregation(
        order_detail_fact, "is_formal_sales_status", value_column="recorded_profit_amount"
    ),
    MetricName.RECORDED_PROFIT_RATE: MetricAggregation(
        order_detail_fact,
        "is_formal_sales_status",
        value_column="recorded_profit_amount",
        denominator_column="recorded_sales_amount",
    ),
}
FINANCE_METRIC_AGGREGATIONS: dict[MetricName, MetricAggregation] = {
    MetricName.EXPENSE_AMOUNT: MetricAggregation(
        expense_detail_fact, "is_formal_expense_status", value_column="recorded_expense_amount"
    ),
}
CRM_METRIC_AGGREGATIONS: dict[MetricName, MetricAggregation] = {
    MetricName.LEAD_COUNT: MetricAggregation(
        lead_pipeline_fact, "is_formal_lead_status", count_rows=True, unit="个"
    ),
    MetricName.PIPELINE_AMOUNT: MetricAggregation(
        lead_pipeline_fact, "is_formal_lead_status", value_column="pipeline_amount"
    ),
}


@dataclass(frozen=True)
class MetricQueryPlan:
    """只包含白名单指标、显式日期和受控数据源的查询计划。"""

    metric: MetricName
    business_dates: tuple[date, ...]
    source_system: str

    def __post_init__(self) -> None:
        if not isinstance(self.metric, MetricName):
            raise StructuredMetricError("METRIC_NOT_ALLOWLISTED")
        if not self.business_dates or len(self.business_dates) > MAX_METRIC_DATE_SCOPE:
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
            status_filter=METRIC_STATUS_FILTERS[self.plan.metric],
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


DATE_PATTERN = EXPLICIT_DATE_PATTERN
SQL_MARKERS = (";", "--", "/*", "*/")
METRIC_FORMULAS = {
    MetricName.SALES_AMOUNT: "SUM(recorded_sales_amount) WHERE is_formal_sales_status=true",
    MetricName.SALES_QUANTITY: "SUM(item_quantity) WHERE is_formal_sales_status=true",
    MetricName.RECORDED_PROFIT: "SUM(recorded_profit_amount) WHERE is_formal_sales_status=true",
    MetricName.RECORDED_PROFIT_RATE: "SUM(recorded_profit_amount) / SUM(recorded_sales_amount) WHERE is_formal_sales_status=true",
    MetricName.EXPENSE_AMOUNT: "SUM(recorded_expense_amount) WHERE is_formal_expense_status=true",
    MetricName.LEAD_COUNT: "COUNT(source_lead_id) WHERE is_formal_lead_status=true",
    MetricName.PIPELINE_AMOUNT: "SUM(pipeline_amount) WHERE is_formal_lead_status=true",
}
METRIC_STATUS_FILTERS = {
    MetricName.SALES_AMOUNT: "is_formal_sales_status=true",
    MetricName.SALES_QUANTITY: "is_formal_sales_status=true",
    MetricName.RECORDED_PROFIT: "is_formal_sales_status=true",
    MetricName.RECORDED_PROFIT_RATE: "is_formal_sales_status=true",
    MetricName.EXPENSE_AMOUNT: "is_formal_expense_status=true",
    MetricName.LEAD_COUNT: "is_formal_lead_status=true",
    MetricName.PIPELINE_AMOUNT: "is_formal_lead_status=true",
}
METRIC_LABELS = {
    MetricName.SALES_AMOUNT: "销售额",
    MetricName.SALES_QUANTITY: "销量",
    MetricName.RECORDED_PROFIT: "记录利润",
    MetricName.RECORDED_PROFIT_RATE: "记录利润率",
    MetricName.EXPENSE_AMOUNT: "报销金额",
    MetricName.LEAD_COUNT: "线索数",
    MetricName.PIPELINE_AMOUNT: "商机金额",
}


def plan_structured_metric_question(question: str, *, source_system: str) -> MetricQueryPlan:
    """用确定性规则把一个窄范围问题编译为查询计划。

    支持单日查询、两个明确业务日期的对比，以及“截至 X 近 N 天”的
    趋势范围（N ≤ 31）。日期和指标以外的自然语言不会进入数据库查询。
    指标解析仅识别词表内的关键词；跨域或一词多指标一律拒绝。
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
    # 阶段 14：财务与 CRM 指标关键词（与既有词表互斥，同一问题命中多个指标则拒绝）
    if "报销金额" in normalized or "报销费用" in normalized or "报销额" in normalized:
        metric_matches.append(MetricName.EXPENSE_AMOUNT)
    if "商机金额" in normalized or "商机额" in normalized:
        metric_matches.append(MetricName.PIPELINE_AMOUNT)
    if any(
        keyword in normalized for keyword in ("线索数", "商机数", "线索量", "线索数量", "商机数量")
    ):
        metric_matches.append(MetricName.LEAD_COUNT)
    if len(metric_matches) != 1:
        raise StructuredMetricError("METRIC_NOT_ALLOWLISTED")

    date_matches = DATE_PATTERN.findall(normalized)
    trend_match = TREND_RANGE_PATTERN.search(normalized)
    if trend_match is not None:
        window = int(trend_match.group(1))
        if window < 2 or window > MAX_METRIC_DATE_SCOPE:
            raise StructuredMetricError("DATE_SCOPE_NOT_SUPPORTED")
        if len(date_matches) != 1:
            raise StructuredMetricError("DATE_SCOPE_NOT_SUPPORTED")
        try:
            anchor = date(*(int(part) for part in re.split(r"[-/]", date_matches[0])))
        except ValueError as error:
            raise StructuredMetricError("DATE_SCOPE_NOT_SUPPORTED") from error
        business_dates = tuple(
            anchor - timedelta(days=offset) for offset in range(window - 1, -1, -1)
        )
    else:
        if not date_matches or len(date_matches) > 2:
            raise StructuredMetricError("DATE_SCOPE_NOT_SUPPORTED")
        try:
            business_dates = tuple(
                date(*(int(part) for part in re.split(r"[-/]", value))) for value in date_matches
            )
        except ValueError as error:
            raise StructuredMetricError("DATE_SCOPE_NOT_SUPPORTED") from error

    return MetricQueryPlan(
        metric=metric_matches[0],
        business_dates=business_dates,
        source_system=source_system.strip(),
    )


class ControlledMetricQueryService:
    """执行固定的 SQLAlchemy Core 聚合，不提供通用查询接口。

    每个服务实例绑定一个 source_system 与一张白名单聚合映射；请求落在
    映射之外的指标（含跨域查询）一律拒绝为 METRIC_NOT_ALLOWLISTED。
    """

    def __init__(
        self,
        engine: Engine,
        *,
        source_system: str,
        aggregations: dict[MetricName, MetricAggregation] | None = None,
    ) -> None:
        if not source_system.strip():
            raise ValueError("source_system 不能为空")
        self.engine = engine
        self.source_system = source_system.strip()
        self._aggregations = (
            aggregations if aggregations is not None else RETAIL_METRIC_AGGREGATIONS
        )
        if not self._aggregations:
            raise ValueError("aggregations 不能为空")

    def execute_question(self, question: str) -> MetricQueryResult:
        return self.execute(
            plan_structured_metric_question(question, source_system=self.source_system)
        )

    def execute(self, plan: MetricQueryPlan) -> MetricQueryResult:
        if plan.source_system != self.source_system:
            raise StructuredMetricError("SOURCE_SYSTEM_NOT_ALLOWED")
        aggregation = self._aggregations.get(plan.metric)
        if aggregation is None:
            raise StructuredMetricError("METRIC_NOT_ALLOWLISTED")
        table = aggregation.table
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

        status_column = getattr(table.c, aggregation.status_column)
        if aggregation.count_rows:
            numerator_expr = func.count(getattr(table.c, "source_lead_id"))
        else:
            numerator_expr = func.sum(getattr(table.c, aggregation.value_column))
        denominator_column = (
            getattr(table.c, aggregation.denominator_column)
            if aggregation.denominator_column
            else None
        )
        columns = [
            table.c.business_date,
            func.coalesce(numerator_expr, 0).label("numerator"),
        ]
        if denominator_column is not None:
            columns.append(func.coalesce(func.sum(denominator_column), 0).label("denominator"))
        statement = (
            select(*columns)
            .where(
                table.c.data_version_id == current["data_version_id"],
                status_column.is_(True),
                table.c.business_date.in_(plan.business_dates),
            )
            .group_by(table.c.business_date)
            .order_by(table.c.business_date)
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
        f"仅纳入{_status_description(metric)}；当前结果不是实时数据。",
    ]
    return "".join(part for part in parts if part)


def _status_description(metric: MetricName) -> str:
    if metric == MetricName.EXPENSE_AMOUNT:
        return "正式报销状态对应记录"
    if metric in {MetricName.LEAD_COUNT, MetricName.PIPELINE_AMOUNT}:
        return "正式线索状态对应记录"
    return "已完成或已关闭对应的正式销售状态"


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


def render_trend_query_result(result: MetricQueryResult) -> str:
    """近 N 天趋势固定模板：逐日数值 + 首末变化，不调用模型。"""
    metric = result.plan.metric
    values = result.values_by_date
    currency = result.currency
    entries = "；".join(
        f"{business_date.isoformat()} {_format_metric_value(metric, value, currency)}"
        for business_date, value in values
    )
    parts = [
        f"{METRIC_LABELS[metric]}（近 {len(values)} 天趋势）：{entries}。",
        _render_trend_delta(metric, values, currency),
        f"公式：{METRIC_FORMULAS[metric]}。",
        f"业务日期：{values[0][0].isoformat()} 至 {values[-1][0].isoformat()}（自然日，两端包含）。",
        f"数据版本：{result.data_version_key}（{result.data_version_id}）；来源系统：{result.plan.source_system}。",
        "仅纳入正式状态对应记录；当前结果不是实时数据。",
    ]
    return "".join(part for part in parts if part)


def _render_trend_delta(
    metric: MetricName,
    values: tuple[tuple[date, Decimal | None], ...],
    currency: str | None = None,
) -> str:
    first_date, first = values[0]
    last_date, last = values[-1]
    if first is None or last is None:
        return (
            f"变化：{first_date.isoformat()} 至 {last_date.isoformat()} 中至少一日不可计算，"
            "整体变化率未给出。"
        )
    difference = last - first
    change_rate = None if first == 0 else difference / first
    change_text = "不可计算（首日为 0）" if change_rate is None else _format_percent(change_rate)
    if metric == MetricName.RECORDED_PROFIT_RATE:
        return (
            f"变化：以 {first_date.isoformat()} 为基准，{last_date.isoformat()} 的变化为"
            f" {_format_percentage_points(difference)}。"
        )
    return (
        f"变化：以 {first_date.isoformat()} 为基准，{last_date.isoformat()} 的差值为"
        f" {_format_metric_value(metric, difference, currency)}，整体变化率为 {change_text}。"
    )


def _format_metric_value(
    metric: MetricName, value: Decimal | None, currency: str | None = None
) -> str:
    if value is None:
        return "不可计算（销售额为 0）"
    if metric == MetricName.RECORDED_PROFIT_RATE:
        return _format_percent(value)
    unit = _metric_units.get(metric)
    if unit:
        return f"{_round(value)} {unit}"
    if not currency:
        return _round(value)
    return f"{_round(value)} {currency}"


_metric_units: dict[MetricName, str] = {
    MetricName.SALES_QUANTITY: "件",
    MetricName.LEAD_COUNT: "个",
}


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
