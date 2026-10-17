# =============================================================================
# QA Core 模块说明：backend/app/intent_refinement.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""主 Agent 意图细化的严格 JSON 合同。

确定性路由永远先执行。仅当未来显式启用的模型细化器处理低风险歧义时，模型输出
也必须经过本模块的白名单解析；它不能直接决定工具参数、权限或业务事实。
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Protocol

from app.routing import Intent, RouteDecision

INTENT_REFINEMENT_CONTRACT = "intent-refinement-json-v1"
_ALLOWED_FIELDS = frozenset({"intent", "confidence", "needs_clarification"})


class IntentRefinementError(ValueError):
    """模型细化结果不满足严格合同。"""


@dataclass(frozen=True)
class IntentRefinement:
    intent: Intent
    confidence: float
    needs_clarification: bool

    def __post_init__(self) -> None:
        if (
            not isinstance(self.intent, Intent)
            or type(self.confidence) not in {int, float}
            or not math.isfinite(self.confidence)
            or not 0.0 <= self.confidence <= 1.0
            or type(self.needs_clarification) is not bool
        ):
            raise IntentRefinementError("INTENT_REFINEMENT_VALUE_INVALID")


class IntentRefiner(Protocol):
    """只细化已脱敏的意图候选；不能调用工具或返回事实。"""

    def refine(self, *, candidate: RouteDecision) -> IntentRefinement: ...


def parse_intent_refinement_json(payload: str) -> IntentRefinement:
    """解析模型 JSON，不容忍额外字段、未知意图或越界置信度。"""
    if not isinstance(payload, str) or len(payload) > 4096:
        raise IntentRefinementError("INTENT_REFINEMENT_JSON_INVALID")

    def strict_object(pairs):
        result = {}
        for key, item in pairs:
            if key in result:
                raise IntentRefinementError("INTENT_REFINEMENT_DUPLICATE_FIELDS")
            result[key] = item
        return result

    def reject_constant(value):
        raise IntentRefinementError("INTENT_REFINEMENT_JSON_INVALID")

    try:
        value = json.loads(payload, object_pairs_hook=strict_object, parse_constant=reject_constant)
    except (TypeError, json.JSONDecodeError) as error:
        raise IntentRefinementError("INTENT_REFINEMENT_JSON_INVALID") from error
    if not isinstance(value, dict) or set(value) != _ALLOWED_FIELDS:
        raise IntentRefinementError("INTENT_REFINEMENT_FIELDS_INVALID")
    try:
        intent = Intent(value["intent"])
        confidence = value["confidence"]
    except (KeyError, TypeError, ValueError) as error:
        raise IntentRefinementError("INTENT_REFINEMENT_VALUE_INVALID") from error
    return IntentRefinement(
        intent=intent,
        confidence=confidence,
        needs_clarification=value["needs_clarification"],
    )


def apply_refinement(candidate: RouteDecision, refinement: IntentRefinement) -> RouteDecision:
    """仅允许低风险歧义被细化；高风险/事实边界保持确定性结果。"""
    # Only low-confidence local ambiguity is eligible. Missing business scope
    # and every deterministic business route remain protected.
    allowed = {Intent.KNOWLEDGE_QA, Intent.RAG_DOCUMENT, Intent.CLARIFY}
    if (
        candidate.intent not in {Intent.KNOWLEDGE_QA, Intent.CLARIFY}
        or candidate.reason_code == "MISSING_QUERY_SCOPE"
        or candidate.confidence >= 0.8
        or refinement.intent not in allowed
        or refinement.confidence < 0.8
    ):
        return candidate
    if refinement.needs_clarification:
        return RouteDecision(
            Intent.CLARIFY,
            refinement.confidence,
            "模型细化确认当前信息不足；仍由确定性追问模板收口。",
            "MODEL_REFINEMENT_CLARIFY",
        )
    return RouteDecision(
        refinement.intent,
        refinement.confidence,
        "模型细化仅在确定性候选之后生效；工具仍由服务端白名单决定。",
        "MODEL_REFINEMENT_CONFIRMED",
    )
