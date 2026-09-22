# =============================================================================
# QA Core 模块说明：backend/app/domain_snapshots.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""多业务域受控单据快照：按来源编号在已发布版本内返回白名单字段。

快照只读当前已发布版本；编号未命中返回 None，版本缺失抛受控错误，
绝不推测。返回字段由每个域合同的 field_labels 白名单决定，值按合同
顺序输出为 (中文标签, 值)，不含自由文本明细。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.engine import Engine

from app.import_models import (
    expense_detail_fact,
    lead_pipeline_fact,
    refund_detail_fact,
)
from app.query_versions import resolve_current_published_data_version
from app.structured_metrics import StructuredMetricError

FINANCE_SNAPSHOT_SOURCE_SYSTEM = "public-synthetic-finance"
CRM_SNAPSHOT_SOURCE_SYSTEM = "public-synthetic-crm"
REFUND_SNAPSHOT_SOURCE_SYSTEM = "public-synthetic-refund"


@dataclass(frozen=True)
class SnapshotContract:
    """域快照合同：事实表、来源编号列、未命中错误码与受控字段白名单。"""

    kind_label: str
    source_system: str
    fact_table: object
    source_id_column: str
    not_found_code: str
    field_labels: tuple[tuple[str, str], ...]  # (列名, 中文标签)


EXPENSE_SNAPSHOT_CONTRACT = SnapshotContract(
    kind_label="报销单",
    source_system=FINANCE_SNAPSHOT_SOURCE_SYSTEM,
    fact_table=expense_detail_fact,
    source_id_column="source_expense_id",
    not_found_code="EXPENSE_NOT_FOUND",
    field_labels=(
        ("source_expense_id", "报销单号"),
        ("expense_category", "类别"),
        ("department_name", "部门"),
        ("expense_status", "状态"),
        ("business_date", "业务日期"),
        ("recorded_expense_amount", "报销金额"),
    ),
)
LEAD_SNAPSHOT_CONTRACT = SnapshotContract(
    kind_label="商机",
    source_system=CRM_SNAPSHOT_SOURCE_SYSTEM,
    fact_table=lead_pipeline_fact,
    source_id_column="source_lead_id",
    not_found_code="LEAD_NOT_FOUND",
    field_labels=(
        ("source_lead_id", "商机编号"),
        ("lead_stage", "阶段"),
        ("source_channel", "来源渠道"),
        ("owner_region", "所属区域"),
        ("lead_status", "状态"),
        ("business_date", "业务日期"),
        ("pipeline_amount", "商机金额"),
    ),
)
REFUND_SNAPSHOT_CONTRACT = SnapshotContract(
    kind_label="退款单",
    source_system=REFUND_SNAPSHOT_SOURCE_SYSTEM,
    fact_table=refund_detail_fact,
    source_id_column="source_refund_id",
    not_found_code="REFUND_NOT_FOUND",
    field_labels=(
        ("source_refund_id", "退款单号"),
        ("source_order_id", "关联订单"),
        ("refund_status", "状态"),
        ("refund_reason_code", "原因代码"),
        ("business_date", "业务日期"),
        ("refund_amount", "退款金额"),
    ),
)


@dataclass(frozen=True)
class DomainSnapshotResult:
    """受控快照凭证：按合同顺序输出的白名单 (标签, 值) 与数据版本。"""

    kind_label: str
    data_version_id: str
    data_version_key: str
    source_system: str
    labeled_values: tuple[tuple[str, object], ...]


def render_snapshot_result(result: DomainSnapshotResult) -> str:
    """固定模板输出快照受控字段，不调用模型。"""
    entries = "；".join(f"{label}={value}" for label, value in result.labeled_values)
    return (
        f"{result.kind_label}快照：{entries}。"
        f"数据版本：{result.data_version_key}（{result.data_version_id}）；"
        f"来源系统：{result.source_system}。仅返回受控字段，详情以来源系统展示为准。"
    )


class DomainSnapshotService:
    """按来源编号在已发布版本内查询受控单据快照。"""

    def __init__(self, engine: Engine, *, contract: SnapshotContract) -> None:
        self.engine = engine
        self.contract = contract

    def lookup(self, source_id: str) -> DomainSnapshotResult | None:
        """返回白名单快照；编号未命中返回 None，版本缺失抛受控错误。"""
        contract = self.contract
        current = resolve_current_published_data_version(
            self.engine, source_system=contract.source_system
        )
        if current is None:
            raise StructuredMetricError("NO_PUBLISHED_DATA_VERSION")
        table = contract.fact_table
        statement = (
            select(table)
            .where(
                table.c.data_version_id == current["data_version_id"],
                getattr(table.c, contract.source_id_column) == source_id,
            )
            .limit(1)
        )
        with self.engine.connect() as connection:
            row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            return None
        labeled_values = tuple(
            (label, _safe_field_value(row.get(column_name)))
            for column_name, label in contract.field_labels
        )
        return DomainSnapshotResult(
            kind_label=contract.kind_label,
            data_version_id=str(current["data_version_id"]),
            data_version_key=str(current["version_key"]),
            source_system=contract.source_system,
            labeled_values=labeled_values,
        )


def _safe_field_value(value: object) -> object:
    """日期序列化；其余受控短字段原样返回。"""
    if isinstance(value, date):
        return value.isoformat()
    return value
