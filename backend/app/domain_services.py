# =============================================================================
# QA Core 模块说明：backend/app/domain_services.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""阶段 14 多业务域服务装配：财务/CRM 指标服务与域单据快照服务的环境工厂。

测试环境（QA_CORE_TESTING=true）或未配置数据库时返回 None，让各消费方
（引擎、工具注册表）保持依赖缺失即受控降级的既有语义。
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from app.domain_snapshots import (
    CRM_SNAPSHOT_SOURCE_SYSTEM,
    EXPENSE_SNAPSHOT_CONTRACT,
    FINANCE_SNAPSHOT_SOURCE_SYSTEM,
    LEAD_SNAPSHOT_CONTRACT,
    REFUND_SNAPSHOT_CONTRACT,
    DomainSnapshotService,
)
from app.runtime_reliability import create_runtime_engine
from app.structured_metrics import (
    CRM_METRIC_AGGREGATIONS,
    FINANCE_METRIC_AGGREGATIONS,
    ControlledMetricQueryService,
)

_SNAPSHOT_CONTRACTS = (
    ("expense", EXPENSE_SNAPSHOT_CONTRACT),
    ("lead", LEAD_SNAPSHOT_CONTRACT),
    ("refund", REFUND_SNAPSHOT_CONTRACT),
)


@dataclass(frozen=True)
class DomainRuntimeServices:
    finance_metrics: ControlledMetricQueryService
    crm_metrics: ControlledMetricQueryService
    snapshot_services: dict[str, DomainSnapshotService]


def domain_services_from_environment() -> DomainRuntimeServices | None:
    """仅在本机已显式配置数据库时启用多域服务；来源系统固定为公开合成域。"""
    if os.getenv("QA_CORE_TESTING", "false").strip().lower() == "true":
        return None
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    if not database_url:
        return None
    engine = create_runtime_engine(database_url)
    snapshot_services = {
        key: DomainSnapshotService(engine, contract=contract)
        for key, contract in _SNAPSHOT_CONTRACTS
    }
    return DomainRuntimeServices(
        finance_metrics=ControlledMetricQueryService(
            engine,
            source_system=FINANCE_SNAPSHOT_SOURCE_SYSTEM,
            aggregations=FINANCE_METRIC_AGGREGATIONS,
        ),
        crm_metrics=ControlledMetricQueryService(
            engine,
            source_system=CRM_SNAPSHOT_SOURCE_SYSTEM,
            aggregations=CRM_METRIC_AGGREGATIONS,
        ),
        snapshot_services=snapshot_services,
    )
