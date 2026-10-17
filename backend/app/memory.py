# =============================================================================
# QA Core 模块说明：backend/app/memory.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""进程内、短期且受限的会话实体与偏好记忆。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from threading import Lock
from time import monotonic
from typing import Callable, Protocol

ORDER_PATTERN = re.compile(r"(?<![a-z0-9_])ORD[-_]?\d{4,}(?![a-z0-9_])", re.IGNORECASE)
PRODUCT_PATTERN = re.compile(r"(?<![a-z0-9_])(?:P\d{4,}|DUMMY-\d+)(?![a-z0-9_])", re.IGNORECASE)
# 阶段 14：多业务域受控单据编号（财务报销单 / 销售商机 / 客服退款单）
EXPENSE_PATTERN = re.compile(r"(?<![a-z0-9_])EXP[-_]?\d{4,}(?![a-z0-9_])", re.IGNORECASE)
LEAD_PATTERN = re.compile(r"(?<![a-z0-9_])LEAD[-_]?\d{4,}(?![a-z0-9_])", re.IGNORECASE)
REFUND_PATTERN = re.compile(r"(?<![a-z0-9_])RFD[-_]?\d{4,}(?![a-z0-9_])", re.IGNORECASE)
NUMBERED_REPLY_PATTERN = re.compile(r"^\s*(?:第\s*)?(\d{1,2})\s*$")
NUMBERED_OPTION_PATTERN = re.compile(r"(?:^|\n)\s*(\d{1,2})\s*[.、)）:：]\s*([^\n]+)", re.MULTILINE)
DEFAULT_SESSION_TTL_SECONDS = 30 * 60
MAX_RECENT_TURNS = 8
MAX_SHORT_CONTEXT_TURNS = 3
MAX_SHORT_CONTEXT_USER_CHARS = 240
MAX_SHORT_CONTEXT_ASSISTANT_CHARS = 480
MEMORY_FACT_KEYS = frozenset(
    {
        "order_id",
        "product_id",
        "expense_id",
        "lead_id",
        "refund_id",
        "last_entity_type",
        "active_intent",
        "last_tool_names",
        "answer_style",
        "answer_language",
    }
)
_ENTITY_FACT_KEYS = {
    "order": "order_id",
    "product": "product_id",
    "expense": "expense_id",
    "lead": "lead_id",
    "refund": "refund_id",
}
_SAFE_INTENT_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_SAFE_TOOL_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_MAX_CONTEXT_TOOL_NAMES = 6

_ANSWER_STYLE_PATTERNS = (("简洁", "concise"), ("详细", "detailed"))
_LANGUAGE_PATTERNS = (("中文", "zh-CN"), ("英文", "en"))


@dataclass(frozen=True)
class RecentConversationTurn:
    """仅供本地 Mock 运行时理解指代的受限短期对话片段。"""

    user_text: str
    assistant_text: str


@dataclass(frozen=True)
class SessionContext:
    """可安全返回给客户端的会话承接摘要，不包含业务事实或原文。"""

    active_intent: str | None = None
    entity_type: str | None = None
    entity_id: str | None = None
    tool_names: tuple[str, ...] = ()


@dataclass
class SessionState:
    facts: dict[str, str] = field(default_factory=dict)
    recent_turn_count: int = 0
    recent_context: list[RecentConversationTurn] = field(default_factory=list)
    last_activity_at: float = 0.0


class ConversationContextRepository(Protocol):
    """可选的持久化状态仓库；只允许安全事实，绝不保存对话正文。"""

    def load(self, session_id: str) -> tuple[dict[str, str], int] | None: ...

    def save(self, session_id: str, facts: dict[str, str], recent_turn_count: int) -> None: ...

    def clear(self, session_id: str) -> bool: ...


class ConversationMemory:
    """短期实体/偏好 Memory；仅 Mock 可选择保留受限的最近上下文。"""

    def __init__(
        self,
        *,
        session_ttl_seconds: float = DEFAULT_SESSION_TTL_SECONDS,
        clock: Callable[[], float] = monotonic,
        retain_recent_turns: bool = False,
        context_repository: ConversationContextRepository | None = None,
    ) -> None:
        if session_ttl_seconds <= 0:
            raise ValueError("session_ttl_seconds 必须大于 0")
        self._sessions: dict[str, SessionState] = {}
        self._lock = Lock()
        self._session_ttl_seconds = session_ttl_seconds
        self._clock = clock
        self._retain_recent_turns = retain_recent_turns
        self._context_repository = context_repository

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
        if _is_product_analysis_continuation(normalized, facts):
            product_id = facts["product_id"]
            return f"继续围绕商品 {product_id} 的商品经营分析：{normalized}"
        if any(
            phrase in normalized
            for phrase in ("这个订单", "该订单", "它的物流", "它发货", "它到哪")
        ):
            order_id = facts.get("order_id")
            if order_id:
                return f"{normalized}（指订单 {order_id}）"
        if any(
            phrase in normalized
            for phrase in (
                "这个商品",
                "该商品",
                "这个产品",
                "该产品",
                "这款商品",
                "这个耳机",
                "这款耳机",
                "它多少钱",
                "它有货",
                "它的库存",
            )
        ):
            product_id = facts.get("product_id")
            if product_id:
                return f"{normalized}（指商品 {product_id}）"
        for entity_type, phrases in (
            ("expense", ("这个报销单", "这笔报销", "该报销单")),
            ("lead", ("这个商机", "该商机", "这个线索")),
            ("refund", ("这个退款单", "该退款单", "这笔退款")),
        ):
            entity_id = facts.get(_ENTITY_FACT_KEYS[entity_type])
            if entity_id and any(phrase in normalized for phrase in phrases):
                return f"{normalized}（指{entity_type} {entity_id}）"
        if "它" in normalized:
            entity_type = facts.get("last_entity_type")
            entity_id = facts.get(_ENTITY_FACT_KEYS.get(entity_type or "", ""))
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
            if self._retain_recent_turns:
                state.recent_context.append(
                    RecentConversationTurn(
                        user_text=_bounded_context_text(user_text, MAX_SHORT_CONTEXT_USER_CHARS),
                        assistant_text=_bounded_context_text(
                            assistant_text, MAX_SHORT_CONTEXT_ASSISTANT_CHARS
                        ),
                    )
                )
                state.recent_context = state.recent_context[-MAX_SHORT_CONTEXT_TURNS:]
            state.last_activity_at = self._clock()
            self._persist_locked(session_id, state)

    def facts(self, session_id: str) -> dict[str, str]:
        session_id = _validate_session_id(session_id)
        with self._lock:
            state = self._active_state_locked(session_id)
            return _safe_memory_facts(state.facts) if state is not None else {}

    def record_execution_context(
        self,
        session_id: str,
        *,
        intent: str,
        resolved_question: str,
        tool_names: tuple[str, ...] = (),
    ) -> None:
        """记录不含业务数值的本轮处理状态，供下一轮稳定承接。

        统一由 API 边界在所有运行时完成后调用，避免原生、Pi、固定图和
        Supervisor 运行时各自维护一套不一致的上下文。这里仅允许实体编号、
        固定意图名和固定工具名；任何问题、回答、工具结果和业务数值都不入库。
        """
        session_id = _validate_session_id(session_id)
        normalized_intent = intent.strip().lower()
        safe_intent = (
            normalized_intent if _SAFE_INTENT_PATTERN.fullmatch(normalized_intent) else None
        )
        entity_type, entity_id = _extract_entity_reference(resolved_question)
        safe_tools = tuple(
            dict.fromkeys(
                name.strip().lower()
                for name in tool_names
                if isinstance(name, str) and _SAFE_TOOL_PATTERN.fullmatch(name.strip().lower())
            )
        )[:_MAX_CONTEXT_TOOL_NAMES]
        with self._lock:
            state = self._active_state_locked(session_id)
            if state is None:
                state = SessionState()
                self._sessions[session_id] = state
            if safe_intent:
                state.facts["active_intent"] = safe_intent
            if entity_type and entity_id:
                state.facts[_ENTITY_FACT_KEYS[entity_type]] = entity_id
                state.facts["last_entity_type"] = entity_type
            if safe_tools:
                state.facts["last_tool_names"] = ",".join(safe_tools)
            else:
                state.facts.pop("last_tool_names", None)
            state.last_activity_at = self._clock()
            self._persist_locked(session_id, state)

    def context(self, session_id: str) -> SessionContext:
        """返回客户端可解释的最小会话状态；不回显原始问题或回答。"""
        facts = self.facts(session_id)
        entity_type = facts.get("last_entity_type")
        entity_id = facts.get(_ENTITY_FACT_KEYS.get(entity_type or "", ""))
        tool_names = tuple(name for name in facts.get("last_tool_names", "").split(",") if name)
        return SessionContext(
            active_intent=facts.get("active_intent"),
            entity_type=entity_type,
            entity_id=entity_id,
            tool_names=tool_names,
        )

    def turn_count(self, session_id: str) -> int:
        session_id = _validate_session_id(session_id)
        with self._lock:
            state = self._active_state_locked(session_id)
            return state.recent_turn_count if state is not None else 0

    def recent_context(self, session_id: str) -> tuple[RecentConversationTurn, ...]:
        """返回受限 Mock 上下文；默认/Pilot Memory 永远返回空。"""
        if not self._retain_recent_turns:
            return ()
        session_id = _validate_session_id(session_id)
        with self._lock:
            state = self._active_state_locked(session_id)
            return tuple(state.recent_context) if state is not None else ()

    def resolve_numbered_continuation(self, session_id: str, question: str) -> str:
        """把“2”这类明确选项回复合并到最近一轮可见选项中。

        仅 Mock 短期上下文启用；找不到明确编号选项时原样返回，避免猜测。
        """
        if not self._retain_recent_turns:
            return question
        session_id = _validate_session_id(session_id)
        match = NUMBERED_REPLY_PATTERN.fullmatch(question.strip())
        if match is None:
            return question
        selected_number = int(match.group(1))
        with self._lock:
            state = self._active_state_locked(session_id)
            latest_turn = state.recent_context[-1] if state and state.recent_context else None
        if latest_turn is None:
            return question
        selected_option = _numbered_option(latest_turn.assistant_text, selected_number)
        if selected_option is None:
            return question
        return (
            f"上一轮用户问题：{latest_turn.user_text}\n"
            f"用户选择第 {selected_number} 项：{selected_option}"
        )

    def clear(self, session_id: str) -> bool:
        session_id = _validate_session_id(session_id)
        with self._lock:
            removed = self._sessions.pop(session_id, None) is not None
            if self._context_repository is not None:
                removed = self._context_repository.clear(session_id) or removed
            return removed

    def _active_state_locked(self, session_id: str) -> SessionState | None:
        state = self._sessions.get(session_id)
        if state is None and self._context_repository is not None:
            persisted = self._context_repository.load(session_id)
            if persisted is not None:
                facts, recent_turn_count = persisted
                state = SessionState(
                    facts=_safe_memory_facts(facts),
                    recent_turn_count=min(MAX_RECENT_TURNS, max(0, recent_turn_count)),
                    # 单调时钟不跨进程；从持久层恢复后用当前单调时间继续本机 TTL。
                    last_activity_at=self._clock(),
                )
                self._sessions[session_id] = state
        if state is None:
            return None
        if self._clock() - state.last_activity_at >= self._session_ttl_seconds:
            self._sessions.pop(session_id, None)
            if self._context_repository is not None:
                self._context_repository.clear(session_id)
            return None
        return state

    def _persist_locked(self, session_id: str, state: SessionState) -> None:
        if self._context_repository is None:
            return
        self._context_repository.save(
            session_id,
            _safe_memory_facts(state.facts),
            min(MAX_RECENT_TURNS, state.recent_turn_count),
        )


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


def _extract_entity_reference(text: str) -> tuple[str | None, str | None]:
    for entity_type, pattern in (
        ("order", ORDER_PATTERN),
        ("product", PRODUCT_PATTERN),
        ("expense", EXPENSE_PATTERN),
        ("lead", LEAD_PATTERN),
        ("refund", REFUND_PATTERN),
    ):
        match = pattern.search(text)
        if match:
            return entity_type, match.group(0).upper().replace("_", "-")
    return None, None


def _is_product_analysis_continuation(question: str, facts: dict[str, str]) -> bool:
    """只在上一轮明确是商品经营分析且商品编号已知时承接模糊续问。"""
    if facts.get("active_intent") not in {"product_analysis", "product_query"} or not facts.get(
        "product_id"
    ):
        return False
    return any(
        marker in question
        for marker in (
            "继续",
            "下一步",
            "第二步",
            "第2步",
            "怎么优化",
            "如何优化",
            "怎么卖好",
            "卖得更好",
            "怎么做",
            "继续分析",
            "帮我分析",
            "有什么建议",
            "给点建议",
        )
    )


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


def _bounded_context_text(text: str, limit: int) -> str:
    """规范化并截断 Mock 短期上下文，避免把长文本留在内存。"""
    normalized_lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    return "\n".join(normalized_lines)[:limit]


def _numbered_option(text: str, selected_number: int) -> str | None:
    for number, option in NUMBERED_OPTION_PATTERN.findall(text):
        if int(number) == selected_number:
            return option.strip()
    return None


def _safe_memory_facts(facts: dict[str, str]) -> dict[str, str]:
    """只允许指代和展示偏好键参与回答链，业务字段一律忽略。"""
    return {key: value for key, value in facts.items() if key in MEMORY_FACT_KEYS}
