"""进程内会话隔离、关键事实记忆和简单指代消解。"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field
from threading import Lock


ORDER_PATTERN = re.compile(r"\bORD[-_]?\d{4,}\b", re.IGNORECASE)
PRODUCT_PATTERN = re.compile(r"\bP\d{4,}\b", re.IGNORECASE)


@dataclass
class SessionState:
    facts: dict[str, str] = field(default_factory=dict)
    turns: deque[tuple[str, str]] = field(default_factory=lambda: deque(maxlen=8))


class ConversationMemory:
    """隔离保存最多八轮记录和关键事实；回答链只用关键事实做指代消解。"""

    def __init__(self) -> None:
        self._sessions: dict[str, SessionState] = {}
        self._lock = Lock()

    def resolve(self, session_id: str, question: str) -> str:
        session_id = _validate_session_id(session_id)
        normalized = question.strip()
        if not normalized:
            raise ValueError("问题不能为空")
        with self._lock:
            facts = dict(self._sessions.get(session_id, SessionState()).facts)

        if ORDER_PATTERN.search(normalized) or PRODUCT_PATTERN.search(normalized):
            return normalized
        if any(phrase in normalized for phrase in ("这个订单", "该订单", "它的物流", "它发货", "它到哪")):
            order_id = facts.get("order_id")
            if order_id:
                return f"{normalized}（指订单 {order_id}）"
        if any(phrase in normalized for phrase in ("这个商品", "该商品", "它多少钱", "它有货", "它的库存")):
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
        with self._lock:
            state = self._sessions.setdefault(session_id, SessionState())
            if found_order:
                state.facts["order_id"] = found_order
                state.facts["last_entity_type"] = "order"
            if found_product:
                state.facts["product_id"] = found_product
                state.facts["last_entity_type"] = "product"
            state.turns.append((user_text, assistant_text))

    def facts(self, session_id: str) -> dict[str, str]:
        session_id = _validate_session_id(session_id)
        with self._lock:
            return dict(self._sessions.get(session_id, SessionState()).facts)

    def turn_count(self, session_id: str) -> int:
        session_id = _validate_session_id(session_id)
        with self._lock:
            return len(self._sessions.get(session_id, SessionState()).turns)

    def clear(self, session_id: str) -> None:
        session_id = _validate_session_id(session_id)
        with self._lock:
            self._sessions.pop(session_id, None)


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
