# =============================================================================
# QA Core 模块说明：backend/app/pi_turn_trace.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Pi 单轮执行事件的受控关联与摘要，不保存问题或工具结果正文。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from app.observability import log_event

_SUPPORTED_EVENT_TYPES = frozenset(
    {
        "agent_start",
        "tool_execution_start",
        "tool_execution_end",
        "agent_end",
        "agent_settled",
    }
)


class PiTurnTraceError(ValueError):
    """Pi 事件不满足当前受控单轮合同。"""


@dataclass(frozen=True)
class PiTurnSummary:
    """可进入执行记录或诊断的聚合摘要，不包含问题、参数或业务结果。"""

    state: str
    tool_call_count: int
    tool_result_count: int
    failed_tool_count: int
    tool_names: tuple[str, ...]


class PiTurnTrace:
    """关联一轮 Pi 事件，确保工具结束事件能对应已开始的白名单工具。"""

    def __init__(self, *, allowed_tool_names: frozenset[str]) -> None:
        self._allowed_tool_names = allowed_tool_names
        self._started = False
        self._ended = False
        self._settled = False
        self._active_calls: dict[str, str] = {}
        self._tool_names: set[str] = set()
        self._tool_call_count = 0
        self._tool_result_count = 0
        self._failed_tool_count = 0

    def consume(self, event: Mapping[str, Any]) -> None:
        """消费来自 Pi RPC stdout 的单条事件；拒绝未知事件和无效关联。"""
        event_type = _event_type(event)
        if event_type == "agent_start":
            if self._started or self._ended or self._settled:
                raise PiTurnTraceError("PI_TURN_EVENT_SEQUENCE_INVALID")
            self._started = True
            self._log(event_type, outcome="success")
            return
        if event_type == "tool_execution_start":
            self._consume_tool_start(event)
            return
        if event_type == "tool_execution_end":
            self._consume_tool_end(event)
            return
        if event_type == "agent_end":
            if not self._started or self._ended or self._settled or self._active_calls:
                raise PiTurnTraceError("PI_TURN_EVENT_SEQUENCE_INVALID")
            self._ended = True
            self._log(event_type, outcome="success")
            return
        if not self._started or not self._ended or self._active_calls:
            raise PiTurnTraceError("PI_TURN_EVENT_SEQUENCE_INVALID")
        self._settled = True
        self._log(event_type, outcome="success")

    def summary(self) -> PiTurnSummary:
        if not self._settled:
            state = "running" if self._started else "pending"
        elif self._failed_tool_count:
            state = "settled_with_tool_failure"
        else:
            state = "settled"
        return PiTurnSummary(
            state=state,
            tool_call_count=self._tool_call_count,
            tool_result_count=self._tool_result_count,
            failed_tool_count=self._failed_tool_count,
            tool_names=tuple(sorted(self._tool_names)),
        )

    def _consume_tool_start(self, event: Mapping[str, Any]) -> None:
        if not self._started or self._ended or self._settled:
            raise PiTurnTraceError("PI_TURN_EVENT_SEQUENCE_INVALID")
        call_id, tool_name = _tool_identity(event)
        if tool_name not in self._allowed_tool_names or call_id in self._active_calls:
            raise PiTurnTraceError("PI_TURN_TOOL_NOT_ALLOWED")
        self._active_calls[call_id] = tool_name
        self._tool_names.add(tool_name)
        self._tool_call_count += 1
        self._log("tool_execution_start", tool_name=tool_name, outcome="success")

    def _consume_tool_end(self, event: Mapping[str, Any]) -> None:
        if not self._started or self._ended or self._settled:
            raise PiTurnTraceError("PI_TURN_EVENT_SEQUENCE_INVALID")
        call_id, tool_name = _tool_identity(event)
        if self._active_calls.get(call_id) != tool_name:
            raise PiTurnTraceError("PI_TURN_TOOL_ASSOCIATION_INVALID")
        is_error = event.get("isError")
        if not isinstance(is_error, bool):
            raise PiTurnTraceError("PI_TURN_EVENT_INVALID")
        del self._active_calls[call_id]
        self._tool_result_count += 1
        self._failed_tool_count += int(is_error)
        self._log(
            "tool_execution_end",
            tool_name=tool_name,
            outcome="failed" if is_error else "success",
            reason_code="PI_TOOL_RESULT_ERROR" if is_error else "PI_TOOL_RESULT_OK",
        )

    @staticmethod
    def _log(
        event_type: str,
        *,
        tool_name: str | None = None,
        outcome: str,
        reason_code: str = "PI_TURN_EVENT",
    ) -> None:
        log_event(
            "pi.turn_event",
            component="pi_runtime",
            tool_name=tool_name,
            outcome=outcome,
            reason_code=f"{reason_code}:{event_type}",
        )


def _event_type(event: Mapping[str, Any]) -> str:
    event_type = event.get("type")
    if not isinstance(event_type, str) or event_type not in _SUPPORTED_EVENT_TYPES:
        raise PiTurnTraceError("PI_TURN_EVENT_INVALID")
    return event_type


def _tool_identity(event: Mapping[str, Any]) -> tuple[str, str]:
    call_id = event.get("toolCallId")
    tool_name = event.get("toolName")
    if (
        not isinstance(call_id, str)
        or not call_id
        or not isinstance(tool_name, str)
        or not tool_name
    ):
        raise PiTurnTraceError("PI_TURN_EVENT_INVALID")
    return call_id, tool_name
