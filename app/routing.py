"""可解释、可测试的电商场景意图路由。

演示版使用确定性规则，目的是让路由依据可复现。生产系统通常还会加入
模型分类、置信度校准和人工标注数据，这些不在本仓库的实现范围内。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Intent(str, Enum):
    KNOWLEDGE_QA = "knowledge_qa"
    PRODUCT_QUERY = "product_query"
    ORDER_QUERY = "order_query"
    DOCUMENT_MANAGEMENT = "document_management"
    HUMAN_CONFIRMATION = "human_confirmation"


@dataclass(frozen=True)
class RouteDecision:
    intent: Intent
    confidence: float
    reason: str


RISK_NOUNS = ("退款", "退货", "补偿", "赔付")
DIRECT_HUMAN_ACTIONS = (
    "取消订单",
    "修改订单",
    "改地址",
    "修改地址",
    "收货地址",
    "删除订单",
)
ACTION_MARKERS = ("我要", "帮我", "申请", "办理", "执行", "需要", "给我", "给订单")
POLICY_MARKERS = ("政策", "规则", "条件", "流程", "规定")
DOCUMENT_WORDS = ("文档", "知识库", "上传", "资料列表", "文件列表")
ORDER_WORDS = ("订单", "物流", "快递", "签收", "售后进度")
PRODUCT_WORDS = ("商品", "产品", "库存", "价格", "多少钱", "规格", "sku", "有货", "耳机", "键盘", "保温杯")
KNOWLEDGE_POLICY_PHRASES = ("多久发货", "什么时候发货", "发货规则", "七天无理由")


def route_question(question: str) -> RouteDecision:
    """按高风险动作、文档、订单、商品、知识问答的优先级进行路由。"""
    normalized = question.strip().lower()
    risk_noun = next((word for word in RISK_NOUNS if word in normalized), None)
    asks_policy = risk_noun is not None and any(marker in normalized for marker in POLICY_MARKERS) and "ord" not in normalized
    requests_risk_action = risk_noun is not None and (
        "ord" in normalized or any(marker in normalized for marker in ACTION_MARKERS) or normalized.rstrip("？?") == risk_noun
    )
    if any(word in normalized for word in DIRECT_HUMAN_ACTIONS) or requests_risk_action:
        return RouteDecision(Intent.HUMAN_CONFIRMATION, 0.99, "检测到会改变订单或资金状态的高风险动作")
    if any(word in normalized for word in DOCUMENT_WORDS):
        return RouteDecision(Intent.DOCUMENT_MANAGEMENT, 0.96, "命中文档或知识库管理关键词")
    if "ord" in normalized:
        return RouteDecision(Intent.ORDER_QUERY, 0.95, "命中订单、物流或订单编号特征")
    if asks_policy or any(phrase in normalized for phrase in KNOWLEDGE_POLICY_PHRASES):
        return RouteDecision(Intent.KNOWLEDGE_QA, 0.90, "命中不依赖具体订单的通用业务规则问题")
    if any(word in normalized for word in ORDER_WORDS):
        return RouteDecision(Intent.ORDER_QUERY, 0.95, "命中订单或物流业务关键词")
    if any(word in normalized for word in PRODUCT_WORDS) or "p100" in normalized:
        return RouteDecision(Intent.PRODUCT_QUERY, 0.93, "命中商品、库存、价格或 SKU 特征")
    return RouteDecision(Intent.KNOWLEDGE_QA, 0.70, "未命中业务工具规则，进入本地知识库问答")
