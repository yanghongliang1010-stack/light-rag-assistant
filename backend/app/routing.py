# =============================================================================
# QA Core 模块说明：backend/app/routing.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""可解释、可测试的电商场景意图路由。

演示版使用确定性规则，目的是让路由依据可复现。生产系统通常还会加入
模型分类、置信度校准和人工标注数据，这些不在本仓库的实现范围内。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from enum import Enum

from app.memory import EXPENSE_PATTERN, LEAD_PATTERN, REFUND_PATTERN


class Intent(str, Enum):
    STRUCTURED_METRIC = "structured_metric"
    RAG_DOCUMENT = "rag_document"
    MIXED_ANALYSIS = "mixed_analysis"
    CLARIFY = "clarify"
    UNAVAILABLE = "unavailable"
    KNOWLEDGE_QA = "knowledge_qa"
    PRODUCT_QUERY = "product_query"
    INVENTORY_QUERY = "inventory_query"
    PRODUCT_ANALYSIS = "product_analysis"
    ORDER_QUERY = "order_query"
    DOCUMENT_MANAGEMENT = "document_management"
    HUMAN_CONFIRMATION = "human_confirmation"
    SYSTEM_INFO = "system_info"
    # 阶段 14：多业务域扩展
    FINANCE_METRIC = "finance_metric"
    EXPENSE_QUERY = "expense_query"
    CRM_METRIC = "crm_metric"
    LEAD_QUERY = "lead_query"
    REFUND_QUERY = "refund_query"
    TREND_METRIC = "trend_metric"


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
PRODUCT_ANALYSIS_WORDS = (
    "怎么卖",
    "如何卖",
    "卖得更好",
    "卖得好",
    "怎么卖好",
    "怎么销售",
    "如何销售",
    "销售策略",
    "销售方案",
    "营销策略",
    "营销方案",
    "经营策略",
    "运营建议",
    "怎么推广",
    "如何推广",
    "推广方案",
    "卖点怎么",
    "怎么提升销量",
    "提升销量",
    "提高销量",
    "商品分析",
    "商品经营",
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
    # 阶段 14：多业务域授权文档关键词（财务 / 销售 CRM）
    "报销制度",
    "报销标准",
    "报销政策",
    "报销规则",
    "报销流程",
    "商机跟进",
    "商机阶段",
    "阶段流转",
    "跟进流程",
    "跟进节奏",
    "线索跟进",
    "线索流转",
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
# 阶段 14：各域指标关键词（与既有词表互斥，避免意图串域）
FINANCE_METRIC_WORDS = ("报销金额", "报销额", "报销费用")
CRM_METRIC_WORDS = ("商机金额", "商机额", "线索数", "商机数", "线索量", "线索数量", "商机数量")
TREND_METRIC_WORDS = ("销售额", "销量", "记录利润", "利润率")
TREND_RANGE_PATTERN = re.compile(r"近(\d{1,2})\s*(天|日)")
# 受控单据编号模式（EXPENSE_PATTERN/LEAD_PATTERN/REFUND_PATTERN）从记忆层共享导入，
# 避免路由与记忆/工具解析两处口径漂移。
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
    if any(word in normalized for word in INVENTORY_WORDS) and (
        EXTERNAL_CATALOG_PRODUCT_PATTERN.search(normalized) or _mock_inventory_snapshot_enabled()
    ):
        reason_code = (
            "MOCK_INVENTORY_SNAPSHOT_AVAILABLE"
            if _mock_inventory_snapshot_enabled()
            else "EXTERNAL_CATALOG_PRODUCT_QUERY"
        )
        reason = (
            "命中公开合成 Mock 库存快照与商品查询"
            if _mock_inventory_snapshot_enabled()
            else "命中外部商品目录编号与商品库存查询"
        )
        # 有稳定商品编号时读取单个商品；没有编号的“还剩哪些商品”属于
        # 库存清单查询，必须经独立的只读清单 Tool，不能伪装成单品查询。
        is_explicit_product = re.search(r"\bp[0-9][a-z0-9_-]*\b", normalized) is not None
        return RouteDecision(
            Intent.PRODUCT_QUERY
            if is_explicit_product or EXTERNAL_CATALOG_PRODUCT_PATTERN.search(normalized)
            else Intent.INVENTORY_QUERY,
            0.95,
            reason,
            reason_code
            if is_explicit_product or EXTERNAL_CATALOG_PRODUCT_PATTERN.search(normalized)
            else "MOCK_INVENTORY_LIST_AVAILABLE",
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
    # 阶段 14：受控单据编号查询（报销单 / 商机 / 退款单），编号明确则无需追问范围。
    if EXPENSE_PATTERN.search(normalized) is not None:
        return RouteDecision(
            Intent.EXPENSE_QUERY,
            0.95,
            "命中报销单编号查询特征",
            "EXPENSE_ID_QUERY",
        )
    if LEAD_PATTERN.search(normalized) is not None:
        return RouteDecision(
            Intent.LEAD_QUERY,
            0.95,
            "命中商机编号查询特征",
            "LEAD_ID_QUERY",
        )
    if REFUND_PATTERN.search(normalized) is not None:
        return RouteDecision(
            Intent.REFUND_QUERY,
            0.95,
            "命中退款单编号查询特征",
            "REFUND_ID_QUERY",
        )
    if TREND_RANGE_PATTERN.search(normalized) is not None and any(
        word in normalized for word in TREND_METRIC_WORDS
    ):
        return RouteDecision(
            Intent.TREND_METRIC,
            0.92,
            "命中近 N 天零售指标趋势问题",
            "TREND_DATA_REQUIRED",
        )
    is_document_question = any(word in normalized for word in RAG_DOCUMENT_WORDS) or asks_policy
    has_structured_request = any(word in normalized for word in STRUCTURED_WORDS)
    is_operational_sop_question = any(
        phrase in normalized for phrase in ("运营复盘", "复盘流程", "直播结束后")
    )
    has_analysis_request = any(
        word in normalized
        for word in (*MIXED_WORDS, *STRUCTURED_WORDS, *FINANCE_METRIC_WORDS, *CRM_METRIC_WORDS)
    )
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
    # 商品资料查询与商品经营分析分开：后者必须进入“商品事实 + 商品级经营
    # 快照”的双证据链，不能因为包含“耳机/商品”等词而提前退化成目录卡片。
    if any(word in normalized for word in PRODUCT_ANALYSIS_WORDS):
        return RouteDecision(
            Intent.PRODUCT_ANALYSIS,
            0.94,
            "命中商品经营策略分析表达，需要商品事实与商品级经营快照",
            "PRODUCT_FACT_AND_PERFORMANCE_REQUIRED",
        )
    if _needs_clarification(normalized):
        return RouteDecision(
            Intent.CLARIFY,
            0.92,
            "问题缺少可执行的时间范围、比较基准、排序指标或对象范围",
            "MISSING_QUERY_SCOPE",
        )
    # 阶段 14：财务 / CRM 指标域问题（自带明确业务日期，白名单指标可计算）。
    if any(word in normalized for word in FINANCE_METRIC_WORDS):
        return RouteDecision(
            Intent.FINANCE_METRIC,
            0.90,
            "命中可由已发布财务数据白名单计算的指标问题",
            "FINANCE_METRIC_DATA_REQUIRED",
        )
    if any(word in normalized for word in CRM_METRIC_WORDS):
        return RouteDecision(
            Intent.CRM_METRIC,
            0.90,
            "命中可由已发布 CRM 数据白名单计算的指标问题",
            "CRM_METRIC_DATA_REQUIRED",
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


def _mock_inventory_snapshot_enabled() -> bool:
    """只有显式公开合成环境可把固定存量当作 Mock 快照回答。"""
    environment = os.getenv("QA_CORE_ENV", "").strip().lower()
    dev_test_mock = (
        environment in {"dev", "test"}
        and os.getenv("QA_CORE_MOCK_SYSTEM_ENABLED", "false").strip().lower() == "true"
    )
    pilot_tool_mock = (
        environment == "pilot"
        and os.getenv("QA_CORE_PILOT_MOCK_TOOLS_ENABLED", "false").strip().lower() == "true"
    )
    return dev_test_mock or pilot_tool_mock


def _needs_clarification(question: str) -> bool:
    """只对已识别的业务分析请求追问，避免把未知问题误导为可计算。"""
    is_business_analysis = any(
        word in question
        for word in (*MIXED_WORDS, *STRUCTURED_WORDS, *FINANCE_METRIC_WORDS, *CRM_METRIC_WORDS)
    )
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
