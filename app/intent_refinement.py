"""主 Agent 意图细化的严格 JSON 合同。

确定性路由永远先执行。仅当未来显式启用的模型细化器处理低风险歧义时，模型输出
也必须经过本模块的白名单解析；它不能直接决定工具参数、权限或业务事实。
"""

from __future__ import annotations

import json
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


class IntentRefiner(Protocol):
    """只细化已脱敏的意图候选；不能调用工具或返回事实。"""

    def refine(self, *, candidate: RouteDecision) -> IntentRefinement: ...


def parse_intent_refinement_json(payload: str) -> IntentRefinement:
    """解析模型 JSON，不容忍额外字段、未知意图或越界置信度。"""
    try:
        value = json.loads(payload)
    except (TypeError, json.JSONDecodeError) as error:
        raise IntentRefinementError("INTENT_REFINEMENT_JSON_INVALID") from error
    if not isinstance(value, dict) or set(value) != _ALLOWED_FIELDS:
        raise IntentRefinementError("INTENT_REFINEMENT_FIELDS_INVALID")
    try:
        intent = Intent(str(value["intent"]))
        confidence = float(value["confidence"])
    except (KeyError, TypeError, ValueError) as error:
        raise IntentRefinementError("INTENT_REFINEMENT_VALUE_INVALID") from error
    if not 0.0 <= confidence <= 1.0 or not isinstance(value["needs_clarification"], bool):
        raise IntentRefinementError("INTENT_REFINEMENT_VALUE_INVALID")
    return IntentRefinement(
        intent=intent,
        confidence=confidence,
        needs_clarification=bool(value["needs_clarification"]),
    )


def apply_refinement(candidate: RouteDecision, refinement: IntentRefinement) -> RouteDecision:
    """仅允许低风险歧义被细化；高风险/事实边界保持确定性结果。"""
    protected = {Intent.HUMAN_CONFIRMATION, Intent.UNAVAILABLE, Intent.SYSTEM_INFO}
    if candidate.intent in protected or refinement.confidence < 0.8:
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
