"""进程内、短期且受限的会话实体与偏好记忆。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from threading import Lock
from time import monotonic
from typing import Callable

ORDER_PATTERN = re.compile(r"\bORD[-_]?\d{4,}\b", re.IGNORECASE)
PRODUCT_PATTERN = re.compile(r"\b(?:P\d{4,}|DUMMY-\d+)\b", re.IGNORECASE)
# 阶段 14：多业务域受控单据编号（财务报销单 / 销售商机 / 客服退款单）
EXPENSE_PATTERN = re.compile(r"\bEXP[-_]?\d{4,}\b", re.IGNORECASE)
LEAD_PATTERN = re.compile(r"\bLEAD[-_]?\d{4,}\b", re.IGNORECASE)
REFUND_PATTERN = re.compile(r"\bRFD[-_]?\d{4,}\b", re.IGNORECASE)
DEFAULT_SESSION_TTL_SECONDS = 30 * 60
MAX_RECENT_TURNS = 8
MEMORY_FACT_KEYS = frozenset(
    {"order_id", "product_id", "last_entity_type", "answer_style", "answer_language"}
)

_ANSWER_STYLE_PATTERNS = (("简洁", "concise"), ("详细", "detailed"))
_LANGUAGE_PATTERNS = (("中文", "zh-CN"), ("英文", "en"))


@dataclass
class SessionState:
    facts: dict[str, str] = field(default_factory=dict)
    recent_turn_count: int = 0
    last_activity_at: float = 0.0


class ConversationMemory:
    """仅保存短期实体编号和有限展示偏好，绝不保存完整问答或业务事实。"""

    def __init__(
        self,
        *,
        session_ttl_seconds: float = DEFAULT_SESSION_TTL_SECONDS,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        if session_ttl_seconds <= 0:
            raise ValueError("session_ttl_seconds 必须大于 0")
        self._sessions: dict[str, SessionState] = {}
        self._lock = Lock()
        self._session_ttl_seconds = session_ttl_seconds
        self._clock = clock

    def resolve(self, session_id: str, question: str) -> str:
        session_id = _validate_session_id(session_id)
        normalized = question.strip()
        if not normalized:
            raise ValueError("问题不能为空")
        with self._lock:
            state = self._active_state_locked(session_id)
            facts = _safe_memory_facts(state.facts) if state is not None else {}

        if (
            ORDER_PATTERN.search(normalized)
            or PRODUCT_PATTERN.search(normalized)
            or EXPENSE_PATTERN.search(normalized)
            or LEAD_PATTERN.search(normalized)
            or REFUND_PATTERN.search(normalized)
        ):
            return normalized
        if any(
            phrase in normalized
            for phrase in ("这个订单", "该订单", "它的物流", "它发货", "它到哪")
        ):
            order_id = facts.get("order_id")
            if order_id:
                return f"{normalized}（指订单 {order_id}）"
        if any(
            phrase in normalized
            for phrase in ("这个商品", "该商品", "它多少钱", "它有货", "它的库存")
        ):
            product_id = facts.get("product_id")
            if product_id:
                return f"{normalized}（指商品 {product_id}）"
        if "它" in normalized:
            entity_type = facts.get("last_entity_type")
            entity_id = facts.get(f"{entity_type}_id") if entity_type else None
            if entity_id:
                return f"{normalized}（指{entity_type} {entity_id}）"
        return normalized

    def record(
        self,
        session_id: str,
        user_text: str,
        assistant_text: str,
        *,
        order_id: str | None = None,
        product_id: str | None = None,
    ) -> None:
        session_id = _validate_session_id(session_id)
        found_order = order_id or _extract_order_id(user_text)
        found_product = product_id or _extract_product_id(user_text)
        preferences = _extract_low_risk_preferences(user_text)
        with self._lock:
            state = self._active_state_locked(session_id)
            if state is None:
                state = SessionState()
                self._sessions[session_id] = state
            if found_order:
                state.facts["order_id"] = found_order
                state.facts["last_entity_type"] = "order"
            if found_product:
                state.facts["product_id"] = found_product
                state.facts["last_entity_type"] = "product"
            state.facts.update(preferences)
            state.recent_turn_count = min(MAX_RECENT_TURNS, state.recent_turn_count + 1)
            state.last_activity_at = self._clock()

    def facts(self, session_id: str) -> dict[str, str]:
        session_id = _validate_session_id(session_id)
        with self._lock:
            state = self._active_state_locked(session_id)
            return _safe_memory_facts(state.facts) if state is not None else {}

    def turn_count(self, session_id: str) -> int:
        session_id = _validate_session_id(session_id)
        with self._lock:
            state = self._active_state_locked(session_id)
            return state.recent_turn_count if state is not None else 0

    def clear(self, session_id: str) -> bool:
        session_id = _validate_session_id(session_id)
        with self._lock:
            return self._sessions.pop(session_id, None) is not None

    def _active_state_locked(self, session_id: str) -> SessionState | None:
        state = self._sessions.get(session_id)
        if state is None:
            return None
        if self._clock() - state.last_activity_at >= self._session_ttl_seconds:
            self._sessions.pop(session_id, None)
            return None
        return state


def _validate_session_id(session_id: str) -> str:
    normalized = session_id.strip()
    if not normalized or len(normalized) > 80:
        raise ValueError("session_id 长度必须为 1 到 80 个字符")
    return normalized


def _extract_order_id(text: str) -> str | None:
    match = ORDER_PATTERN.search(text)
    return match.group(0).upper().replace("_", "-") if match else None


def _extract_product_id(text: str) -> str | None:
    match = PRODUCT_PATTERN.search(text)
    return match.group(0).upper() if match else None


def _extract_low_risk_preferences(text: str) -> dict[str, str]:
    """只接受有限的展示偏好；日期、数值和规则均不进入 Memory。"""
    preferences: dict[str, str] = {}
    for phrase, style in _ANSWER_STYLE_PATTERNS:
        if phrase in text:
            preferences["answer_style"] = style
            break
    for phrase, language in _LANGUAGE_PATTERNS:
        if phrase in text:
            preferences["answer_language"] = language
            break
    return preferences


def _safe_memory_facts(facts: dict[str, str]) -> dict[str, str]:
    """只允许指代和展示偏好键参与回答链，业务字段一律忽略。"""
    return {key: value for key, value in facts.items() if key in MEMORY_FACT_KEYS}
