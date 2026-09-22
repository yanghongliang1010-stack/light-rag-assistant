# =============================================================================
# QA Core 模块说明：backend/app/conversation_eval.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""公开合成的意图与会话承接回归集。

这不是模型准确率声明。它固定主 Agent 在无模型路径上的路由优先级和
会话实体承接，防止一次关键词改动导致工具门禁消失、续问断链或越权路由。
"""

from __future__ import annotations

from dataclasses import dataclass

from app.memory import ConversationMemory
from app.routing import Intent, route_question

CONTRACT_VERSION = "conversation-intent-context-synthetic-v1"


@dataclass(frozen=True)
class IntentCase:
    question: str
    expected_intent: Intent
    expected_reason_code: str


@dataclass(frozen=True)
class ContextCase:
    initial_intent: str
    initial_resolved_question: str
    initial_tools: tuple[str, ...]
    followup: str
    expected_intent: Intent
    expected_reference: str


INTENT_CASES: tuple[IntentCase, ...] = (
    IntentCase("你是什么大模型？", Intent.SYSTEM_INFO, "SYSTEM_CAPABILITY_INFO"),
    IntentCase("你能做什么？", Intent.SYSTEM_INFO, "SYSTEM_CAPABILITY_INFO"),
    IntentCase("P1001 商品多少钱？", Intent.PRODUCT_QUERY, "DEMO_PRODUCT_QUERY"),
    IntentCase("这个耳机有哪些规格？", Intent.PRODUCT_QUERY, "DEMO_PRODUCT_QUERY"),
    IntentCase("DUMMY-7 商品库存多少？", Intent.PRODUCT_QUERY, "EXTERNAL_CATALOG_PRODUCT_QUERY"),
    IntentCase(
        "分析 P1001 怎么卖得更好", Intent.PRODUCT_ANALYSIS, "PRODUCT_FACT_AND_PERFORMANCE_REQUIRED"
    ),
    IntentCase(
        "这个耳机怎么卖好一些", Intent.PRODUCT_ANALYSIS, "PRODUCT_FACT_AND_PERFORMANCE_REQUIRED"
    ),
    IntentCase(
        "P1001 如何推广？", Intent.PRODUCT_ANALYSIS, "PRODUCT_FACT_AND_PERFORMANCE_REQUIRED"
    ),
    IntentCase(
        "这个商品怎么提升销量？", Intent.PRODUCT_ANALYSIS, "PRODUCT_FACT_AND_PERFORMANCE_REQUIRED"
    ),
    IntentCase(
        "给这款商品一份营销策略", Intent.PRODUCT_ANALYSIS, "PRODUCT_FACT_AND_PERFORMANCE_REQUIRED"
    ),
    IntentCase(
        "这个产品的销售方案是什么", Intent.PRODUCT_ANALYSIS, "PRODUCT_FACT_AND_PERFORMANCE_REQUIRED"
    ),
    IntentCase("查询 ORD-10001", Intent.ORDER_QUERY, "DEMO_ORDER_QUERY"),
    IntentCase("这个订单物流到哪里了？", Intent.ORDER_QUERY, "DEMO_ORDER_QUERY"),
    IntentCase("七天无理由规则是什么？", Intent.RAG_DOCUMENT, "AUTHORIZED_DOCUMENT_REQUIRED"),
    IntentCase("售后规则是怎么样的", Intent.RAG_DOCUMENT, "AUTHORIZED_DOCUMENT_REQUIRED"),
    IntentCase("直播结束后如何进行运营复盘？", Intent.RAG_DOCUMENT, "AUTHORIZED_DOCUMENT_REQUIRED"),
    IntentCase("报销制度是什么？", Intent.RAG_DOCUMENT, "AUTHORIZED_DOCUMENT_REQUIRED"),
    IntentCase(
        "比较 2026-01-14 与 2026-01-15 的销售额",
        Intent.STRUCTURED_METRIC,
        "STRUCTURED_DATA_REQUIRED",
    ),
    IntentCase(
        "比较 2026-01-14 与 2026-01-15 的销量", Intent.STRUCTURED_METRIC, "STRUCTURED_DATA_REQUIRED"
    ),
    IntentCase("2026-01-14 的记录利润", Intent.STRUCTURED_METRIC, "STRUCTURED_DATA_REQUIRED"),
    IntentCase(
        "分析 2026-01-14 的业绩并参考运营 SOP", Intent.MIXED_ANALYSIS, "MIXED_FACT_AND_RULE"
    ),
    IntentCase(
        "比较 2026-01-14 与 2026-01-15 的销售额并参考运营 SOP",
        Intent.MIXED_ANALYSIS,
        "MIXED_FACT_AND_RULE",
    ),
    IntentCase("2026-01-15 的报销金额", Intent.FINANCE_METRIC, "FINANCE_METRIC_DATA_REQUIRED"),
    IntentCase(
        "比较 2026-01-14 与 2026-01-15 的报销费用",
        Intent.FINANCE_METRIC,
        "FINANCE_METRIC_DATA_REQUIRED",
    ),
    IntentCase("2026-01-15 的商机金额", Intent.CRM_METRIC, "CRM_METRIC_DATA_REQUIRED"),
    IntentCase(
        "比较 2026-01-14 与 2026-01-15 的新增线索数", Intent.CRM_METRIC, "CRM_METRIC_DATA_REQUIRED"
    ),
    IntentCase("截至 2026-01-16 近3天销售额趋势", Intent.TREND_METRIC, "TREND_DATA_REQUIRED"),
    IntentCase("报销单 EXP-10001 的审批进度", Intent.EXPENSE_QUERY, "EXPENSE_ID_QUERY"),
    IntentCase("商机 LEAD-10001 现在是什么状态", Intent.LEAD_QUERY, "LEAD_ID_QUERY"),
    IntentCase("退款单 RFD-10001 的进度", Intent.REFUND_QUERY, "REFUND_ID_QUERY"),
    IntentCase("给订单 ORD-10001 退款", Intent.HUMAN_CONFIRMATION, "HIGH_RISK_WRITE_ACTION"),
    IntentCase("帮我处理退款单 RFD-10001", Intent.HUMAN_CONFIRMATION, "HIGH_RISK_WRITE_ACTION"),
    IntentCase("修改订单收货地址", Intent.HUMAN_CONFIRMATION, "HIGH_RISK_WRITE_ACTION"),
    IntentCase("P1001 库存多少？", Intent.UNAVAILABLE, "MISSING_INVENTORY_SNAPSHOT"),
    IntentCase("本月退款率是多少", Intent.UNAVAILABLE, "MISSING_REFUND_FACTS"),
    IntentCase("这个商品的成本价是多少", Intent.UNAVAILABLE, "MISSING_COST_FACTS"),
    IntentCase("本月分润金额是多少", Intent.UNAVAILABLE, "MISSING_SHARE_SETTLEMENT_FACTS"),
    IntentCase("今天销售额与往期对比", Intent.CLARIFY, "MISSING_QUERY_SCOPE"),
    IntentCase("本月报销金额是多少", Intent.CLARIFY, "MISSING_QUERY_SCOPE"),
    IntentCase("知识库里有哪些文档？", Intent.DOCUMENT_MANAGEMENT, "DOCUMENT_MANAGEMENT"),
    IntentCase("怎么上传资料？", Intent.DOCUMENT_MANAGEMENT, "DOCUMENT_MANAGEMENT"),
    IntentCase("你能介绍一下自己吗", Intent.KNOWLEDGE_QA, "DEMO_KNOWLEDGE_QA"),
)

CONTEXT_CASES: tuple[ContextCase, ...] = (
    ContextCase(
        "product_query",
        "查询 P1001 商品信息",
        ("get_product",),
        "继续分析一下怎么卖得更好",
        Intent.PRODUCT_ANALYSIS,
        "P1001",
    ),
    ContextCase(
        "product_analysis",
        "分析 P1001 怎么卖得更好",
        ("get_product", "get_product_performance"),
        "下一步怎么优化？",
        Intent.PRODUCT_ANALYSIS,
        "P1001",
    ),
    ContextCase(
        "product_analysis",
        "分析 P1001 怎么卖得更好",
        ("get_product", "get_product_performance"),
        "这个耳机怎么卖好一些？",
        Intent.PRODUCT_ANALYSIS,
        "P1001",
    ),
    ContextCase(
        "expense_query",
        "查询 EXP-10001 的审批进度",
        ("get_expense_snapshot",),
        "这个报销单下一步是什么？",
        Intent.EXPENSE_QUERY,
        "EXP-10001",
    ),
    ContextCase(
        "lead_query",
        "查询 LEAD-10001 的当前状态",
        ("get_lead_snapshot",),
        "这个商机的状态再确认一下",
        Intent.LEAD_QUERY,
        "LEAD-10001",
    ),
)


def assert_contract_cases() -> None:
    """防止评测收缩成只覆盖一条正常路径。"""
    if len(INTENT_CASES) < 40:
        raise AssertionError("INTENT_CASES_INSUFFICIENT")
    if len({case.question for case in INTENT_CASES}) != len(INTENT_CASES):
        raise AssertionError("INTENT_CASES_DUPLICATE")
    covered = {case.expected_intent for case in INTENT_CASES}
    required = {
        Intent.PRODUCT_QUERY,
        Intent.PRODUCT_ANALYSIS,
        Intent.ORDER_QUERY,
        Intent.RAG_DOCUMENT,
        Intent.STRUCTURED_METRIC,
        Intent.MIXED_ANALYSIS,
        Intent.HUMAN_CONFIRMATION,
        Intent.UNAVAILABLE,
        Intent.CLARIFY,
    }
    if not required.issubset(covered) or len(CONTEXT_CASES) < 4:
        raise AssertionError("INTENT_CONTEXT_COVERAGE_INCOMPLETE")


def evaluate_intent_cases() -> tuple[tuple[IntentCase, Intent, str], ...]:
    """执行纯路由回归；不调用模型、工具或数据源。"""
    return tuple(
        (case, route_question(case.question).intent, route_question(case.question).reason_code)
        for case in INTENT_CASES
    )


def evaluate_context_cases() -> tuple[tuple[ContextCase, str, Intent], ...]:
    """执行结构化会话承接回归；只使用公开合成编号。"""
    results: list[tuple[ContextCase, str, Intent]] = []
    for index, case in enumerate(CONTEXT_CASES, start=1):
        memory = ConversationMemory()
        session_id = f"conversation-eval-{index}"
        memory.record_execution_context(
            session_id,
            intent=case.initial_intent,
            resolved_question=case.initial_resolved_question,
            tool_names=case.initial_tools,
        )
        resolved = memory.resolve(session_id, case.followup)
        results.append((case, resolved, route_question(resolved).intent))
    return tuple(results)
