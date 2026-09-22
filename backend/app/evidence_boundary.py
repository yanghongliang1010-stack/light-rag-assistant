# =============================================================================
# QA Core 模块说明：backend/app/evidence_boundary.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""把缺少条件、事实或文档证据统一转换为安全的用户提示。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EvidenceBoundary:
    answer: str
    answer_mode: str
    reason_code: str


def clarification_boundary(reason_code: str) -> EvidenceBoundary:
    messages = {
        "MISSING_QUERY_SCOPE": (
            "暂不能计算。请补充一个明确的业务日期；如需对比，请同时说明对比日期或对比口径。"
        ),
        "DATE_SCOPE_NOT_SUPPORTED": "请提供一个业务日期，或两个明确日期进行对比。",
        "QUESTION_REQUIRED": "请先输入要查询的指标、业务日期和需要对比的范围。",
    }
    return EvidenceBoundary(
        answer=messages.get(reason_code, "请补充本次查询所需的时间范围、指标或对象范围。"),
        answer_mode="clarify_required",
        reason_code=reason_code,
    )


def unavailable_boundary(reason_code: str) -> EvidenceBoundary:
    messages = {
        "MISSING_INVENTORY_SNAPSHOT": (
            "当前无法回答：已发布数据没有库存快照（snapshot_at、product_id、available_stock），"
            "不能由商品资料或订单明细推测库存。"
        ),
        "MISSING_REFUND_FACTS": (
            "当前无法回答：已发布数据缺少退款编号、状态、金额和完成时间，不能把取消订单当作退款。"
        ),
        "MISSING_REALTIME_FEED": "当前无法回答：系统只有历史已发布批次，未接入实时数据源。",
        "MISSING_COST_FACTS": (
            "当前无法回答：已发布数据没有单位成本或成本生效事实"
            "（cost_amount、cost_effective_at），不能倒推毛利、毛利率或成本。"
        ),
        "MISSING_SHARE_SETTLEMENT_FACTS": (
            "当前无法回答：已发布数据没有分润或佣金结算事实"
            "（settlement_id、share_amount、settled_at、rule_version），不能按猜测比例计算分润。"
        ),
        "MISSING_AFTERSALE_FACTS": (
            "当前无法回答：已发布数据没有售后工单事实"
            "（after_sale_id、status、occurred_at），售后处理进度与明细不可查。"
        ),
        "MISSING_AUTHORIZED_AFTERSALES_RULES": (
            "当前无法回答：没有已授权且可追溯的售后规则文档；"
            "请先导入并发布带来源、版本和生效信息的规则文档。"
        ),
        "NO_PUBLISHED_DATA_VERSION": "当前无法回答：尚无已发布的数据批次，不能使用候选数据或模型猜测。",
        "MISSING_PUBLISHED_DATA_FOR_DATE": (
            "当前无法回答：已发布数据未覆盖所查询的业务日期；"
            "请改选已发布日期或导入该日期的完整数据。"
        ),
        "MISSING_AUTHORIZED_DOCUMENTS": "当前无法回答：没有可用的已授权文档，不能使用通用知识补答。",
        "NO_RELEVANT_AUTHORIZED_EVIDENCE": (
            "当前无法回答：已授权文档中没有与该问题直接相关的有效证据；"
            "请补充具体规则名称，或导入并发布对应文档。"
        ),
        "UNSAFE_QUERY_TEXT": "该查询包含不允许的指令文本，系统不会执行或猜测结果。",
        "METRIC_NOT_ALLOWLISTED": "当前无法回答：该指标没有已批准的计算口径或所需事实字段。",
        "MISSING_COMPLETE_MIXED_EVIDENCE": (
            "当前无法完成混合分析：结构化事实或授权文档证据不完整，系统不会让模型补足缺失内容。"
        ),
        # 阶段 14：域单据快照边界
        "EXPENSE_NOT_FOUND": (
            "当前无法回答：已发布财务版本中没有该报销单编号的快照记录；请核对编号或确认数据已发布。"
        ),
        "LEAD_NOT_FOUND": (
            "当前无法回答：已发布 CRM 版本中没有该商机编号的快照记录；请核对编号或确认数据已发布。"
        ),
        "REFUND_NOT_FOUND": (
            "当前无法回答：已发布客服版本中没有该退款单编号的快照记录；请核对编号或确认数据已发布。"
        ),
        "SNAPSHOT_ID_NOT_RESOLVABLE": (
            "当前无法回答：问题里没有可识别的单据编号；请提供 EXP/LEAD/RFD 编号。"
        ),
        "SNAPSHOT_SERVICE_NOT_CONFIGURED": "当前无法回答：单据快照服务未配置。",
    }
    return EvidenceBoundary(
        answer=messages.get(reason_code, "当前无法取得足够的可追溯证据，系统不会猜测结果。"),
        answer_mode="evidence_unavailable",
        reason_code=reason_code,
    )


def structured_error_boundary(error_code: str) -> EvidenceBoundary:
    if error_code in {"QUESTION_REQUIRED", "DATE_SCOPE_NOT_SUPPORTED"}:
        return clarification_boundary(error_code)
    return unavailable_boundary(error_code)


def rag_error_boundary(error_code: str) -> EvidenceBoundary:
    if error_code == "QUESTION_REQUIRED":
        return clarification_boundary(error_code)
    return unavailable_boundary(error_code)


def mixed_error_boundary(error_code: str) -> EvidenceBoundary:
    if error_code.startswith("STRUCTURED_EVIDENCE_UNAVAILABLE:"):
        return structured_error_boundary(error_code.split(":", maxsplit=1)[1])
    if error_code == "RAG_EVIDENCE_EMPTY":
        return unavailable_boundary("NO_RELEVANT_AUTHORIZED_EVIDENCE")
    if error_code.startswith("RAG_EVIDENCE_UNAVAILABLE:"):
        return rag_error_boundary(error_code.split(":", maxsplit=1)[1])
    return unavailable_boundary("MISSING_COMPLETE_MIXED_EVIDENCE")
