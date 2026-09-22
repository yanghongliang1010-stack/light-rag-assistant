# =============================================================================
# QA Core 模块说明：backend/app/product_performance.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""受控的商品经营快照合同。

这里的快照只包含已登记的商品级聚合事实，刻意不暴露订单、访客、个人信息或
不可核验的转化率。正式运行时可由已发布的结构化数据替换；Mock 体验只读取
公开合成夹具。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Mapping


@dataclass(frozen=True)
class ProductPerformanceSnapshot:
    """商品经营分析所需的最小、可追溯聚合事实。"""

    product_id: str
    business_date_start: date
    business_date_end: date
    paid_sales_quantity: int
    paid_sales_amount: Decimal
    impressions: int
    product_page_visits: int
    add_to_cart_count: int
    paid_order_count: int
    gross_profit_amount: Decimal
    data_version_id: str
    data_version_key: str
    source_system: str


@dataclass(frozen=True)
class ProductPerformanceSnapshotService:
    """只读商品经营快照查询；调用者不得据此推断未提供的漏斗指标。"""

    records: Mapping[str, ProductPerformanceSnapshot]

    def lookup(self, product_id: str) -> ProductPerformanceSnapshot | None:
        return self.records.get(product_id.strip().upper())

    @staticmethod
    def rate(numerator: int, denominator: int) -> Decimal | None:
        """只对夹具已提供的聚合分母计算比率，分母为 0 时明确不可得。"""
        if denominator <= 0:
            return None
        return (Decimal(numerator) / Decimal(denominator) * Decimal("100")).quantize(
            Decimal("0.01")
        )
