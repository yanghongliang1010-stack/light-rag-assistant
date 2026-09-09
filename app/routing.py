"""可解释、可测试的电商场景意图路由。

演示版使用确定性规则，目的是让路由依据可复现。生产系统通常还会加入
模型分类、置信度校准和人工标注数据，这些不在本仓库的实现范围内。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class Intent(str, Enum):
    STRUCTURED_METRIC = "structured_metric"
    RAG_DOCUMENT = "rag_document"
    MIXED_ANALYSIS = "mixed_analysis"
    CLARIFY = "clarify"
    UNAVAILABLE = "unavailable"
    KNOWLEDGE_QA = "knowledge_qa"
    PRODUCT_QUERY = "product_query"
    ORDER_QUERY = "order_query"
    DOCUMENT_MANAGEMENT = "document_management"
    HUMAN_CONFIRMATION = "human_confirmation"
    SYSTEM_INFO = "system_info"


@dataclass(frozen=True)
class RouteDecision:
    intent: Intent
    confidence: float
    reason: str
    reason_code: str = "DEMO_KNOWLEDGE_QA"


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
SYSTEM_INFO_PHRASES = (
    "你是什么大模型",
    "你是什么模型",
    "你用的什么模型",
    "你用什么模型",
    "用的什么大模型",
    "你是谁",
    "你能做什么",
    "你会做什么",
)
ORDER_WORDS = ("订单", "物流", "快递", "签收", "售后进度")
PRODUCT_WORDS = (
    "商品",
    "产品",
    "库存",
    "价格",
    "多少钱",
    "规格",
    "sku",
    "有货",
    "耳机",
    "键盘",
    "保温杯",
)
KNOWLEDGE_POLICY_PHRASES = ("多久发货", "什么时候发货", "发货规则", "七天无理由")
INVENTORY_WORDS = ("库存", "有货", "缺货")
EXTERNAL_CATALOG_PRODUCT_PATTERN = re.compile(r"\bdummy-\d+\b", re.IGNORECASE)
REFUND_FACT_WORDS = ("退款率", "退款金额", "退款额", "退款订单")
COST_FACT_WORDS = ("成本", "毛利", "毛利率", "进价", "成本价")
SHARE_FACT_WORDS = ("分润", "佣金", "提成", "分成比例")
AFTERSALE_FACT_WORDS = ("售后工单", "售后记录", "售后单", "售后处理")
REALTIME_WORDS = ("实时", "实时数据")
RAG_DOCUMENT_WORDS = (
    "sop",
    "运营流程",
    "指标定义",
    "字段说明",
    "发货规则",
    "多久发货",
    "什么时候发货",
    "七天无理由",
    "退款政策",
    "售后规则",
    "售后政策",
    "售后流程",
    "运营复盘",
    "复盘流程",
    "直播结束后",
)
MIXED_WORDS = ("业绩", "改进", "复盘")
MIXED_EVIDENCE_CONNECTORS = ("并参考", "结合", "依据", "同时参考")
STRUCTURED_WORDS = (
    "销售额",
    "销量",
    "热销",
    "top",
    "销售最好",
    "记录利润",
    "利润率",
    "待处理订单",
    "待办订单",
)
AMBIGUOUS_TIME_WORDS = ("今天", "本月", "这个月", "近一周", "近一个月", "往期")
EXPLICIT_DATE_PATTERN = re.compile(r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b")


def route_question(question: str) -> RouteDecision:
    """按合同优先级给出可解释且不执行任何业务查询的路由决定。"""
    normalized = question.strip().lower()
    risk_noun = next((word for word in RISK_NOUNS if word in normalized), None)
    asks_policy = (
        risk_noun is not None
        and any(marker in normalized for marker in POLICY_MARKERS)
        and "ord" not in normalized
    )
    requests_risk_action = risk_noun is not None and (
        "ord" in normalized
        or any(marker in normalized for marker in ACTION_MARKERS)
        or normalized.rstrip("？?") == risk_noun
    )
    if any(word in normalized for word in DIRECT_HUMAN_ACTIONS) or requests_risk_action:
        return RouteDecision(
            Intent.HUMAN_CONFIRMATION,
            0.99,
            "检测到会改变订单或资金状态的高风险动作",
            "HIGH_RISK_WRITE_ACTION",
        )
    if any(phrase in normalized for phrase in SYSTEM_INFO_PHRASES):
        return RouteDecision(
            Intent.SYSTEM_INFO,
            0.99,
            "命中系统身份或能力说明问题",
            "SYSTEM_CAPABILITY_INFO",
        )
    if any(word in normalized for word in DOCUMENT_WORDS):
        return RouteDecision(
            Intent.DOCUMENT_MANAGEMENT, 0.96, "命中文档或知识库管理关键词", "DOCUMENT_MANAGEMENT"
        )
    if any(
        word in normalized for word in INVENTORY_WORDS
    ) and EXTERNAL_CATALOG_PRODUCT_PATTERN.search(normalized):
        return RouteDecision(
            Intent.PRODUCT_QUERY,
            0.95,
            "命中外部商品目录编号与商品库存查询",
            "EXTERNAL_CATALOG_PRODUCT_QUERY",
        )
    if any(word in normalized for word in INVENTORY_WORDS):
        return RouteDecision(
            Intent.UNAVAILABLE,
            0.99,
            "当前数据合同没有库存快照，不能用商品资料或订单明细推测库存",
            "MISSING_INVENTORY_SNAPSHOT",
        )
    if any(word in normalized for word in REFUND_FACT_WORDS):
        return RouteDecision(
            Intent.UNAVAILABLE,
            0.99,
            "当前数据合同没有退款事实或退款处理状态",
            "MISSING_REFUND_FACTS",
        )
    if any(word in normalized for word in COST_FACT_WORDS):
        return RouteDecision(
            Intent.UNAVAILABLE,
            0.99,
            "当前数据合同没有单位成本事实，不能用记录利润倒推毛利或成本",
            "MISSING_COST_FACTS",
        )
    if any(word in normalized for word in SHARE_FACT_WORDS):
        return RouteDecision(
            Intent.UNAVAILABLE,
            0.99,
            "当前数据合同没有分润或佣金结算事实，不能按猜测比例计算分润",
            "MISSING_SHARE_SETTLEMENT_FACTS",
        )
    if any(word in normalized for word in AFTERSALE_FACT_WORDS):
        return RouteDecision(
            Intent.UNAVAILABLE,
            0.99,
            "当前数据合同没有售后工单事实或售后处理状态",
            "MISSING_AFTERSALE_FACTS",
        )
    if any(word in normalized for word in REALTIME_WORDS):
        return RouteDecision(
            Intent.UNAVAILABLE,
            0.99,
            "当前只有历史批次，没有实时数据源",
            "MISSING_REALTIME_FEED",
        )
    is_document_question = any(word in normalized for word in RAG_DOCUMENT_WORDS) or asks_policy
    has_structured_request = any(word in normalized for word in STRUCTURED_WORDS)
    is_operational_sop_question = any(
        phrase in normalized for phrase in ("运营复盘", "复盘流程", "直播结束后")
    )
    has_analysis_request = any(word in normalized for word in (*MIXED_WORDS, *STRUCTURED_WORDS))
    if (
        is_document_question
        and (is_operational_sop_question or not has_analysis_request)
        and not has_structured_request
    ):
        return RouteDecision(
            Intent.RAG_DOCUMENT,
            0.90,
            "命中需要授权文档证据的规则或说明问题",
            "AUTHORIZED_DOCUMENT_REQUIRED",
        )
    if _needs_clarification(normalized):
        return RouteDecision(
            Intent.CLARIFY,
            0.92,
            "问题缺少可执行的时间范围、比较基准、排序指标或对象范围",
            "MISSING_QUERY_SCOPE",
        )
    requires_both_evidence = (
        any(word in normalized for word in MIXED_EVIDENCE_CONNECTORS)
        and any(word in normalized for word in STRUCTURED_WORDS)
        and any(word in normalized for word in RAG_DOCUMENT_WORDS)
    )
    if any(word in normalized for word in MIXED_WORDS) or requires_both_evidence:
        return RouteDecision(
            Intent.MIXED_ANALYSIS,
            0.91,
            "问题同时需要结构化经营事实与规则或评价依据",
            "MIXED_FACT_AND_RULE",
        )
    if is_document_question:
        return RouteDecision(
            Intent.RAG_DOCUMENT,
            0.90,
            "命中需要授权文档证据的规则或说明问题",
            "AUTHORIZED_DOCUMENT_REQUIRED",
        )
    if any(word in normalized for word in STRUCTURED_WORDS):
        return RouteDecision(
            Intent.STRUCTURED_METRIC,
            0.90,
            "命中可由已发布结构化数据白名单计算的业务指标问题",
            "STRUCTURED_DATA_REQUIRED",
        )
    if "ord" in normalized:
        return RouteDecision(
            Intent.ORDER_QUERY, 0.95, "命中订单、物流或订单编号特征", "DEMO_ORDER_QUERY"
        )
    if any(word in normalized for word in ORDER_WORDS):
        return RouteDecision(
            Intent.ORDER_QUERY, 0.95, "命中订单或物流业务关键词", "DEMO_ORDER_QUERY"
        )
    if any(word in normalized for word in PRODUCT_WORDS) or "p100" in normalized:
        return RouteDecision(
            Intent.PRODUCT_QUERY, 0.93, "命中商品、价格或 SKU 特征", "DEMO_PRODUCT_QUERY"
        )
    return RouteDecision(
        Intent.KNOWLEDGE_QA, 0.70, "未命中业务工具规则，进入本地知识库问答", "DEMO_KNOWLEDGE_QA"
    )


def _needs_clarification(question: str) -> bool:
    """只对已识别的业务分析请求追问，避免把未知问题误导为可计算。"""
    is_business_analysis = any(word in question for word in (*MIXED_WORDS, *STRUCTURED_WORDS))
    if not is_business_analysis:
        return False
    if "销售最好" in question or "热销" in question:
        return "销量" not in question and "销售额" not in question
    if any(word in question for word in AMBIGUOUS_TIME_WORDS):
        return not _has_explicit_date(question)
    return not _has_explicit_date(question)


def _has_explicit_date(question: str) -> bool:
    """仅识别 YYYY-MM-DD 或 YYYY/MM/DD，日期解释仍由后续查询计划负责。"""
    return EXPLICIT_DATE_PATTERN.search(question) is not None
