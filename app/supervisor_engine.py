"""受控 Supervisor 模式：固定图优先，受限规则委派其后。

Supervisor 不做自由模型规划。它先尝试已注册固定图；仅当请求路由没有
registered 工作流时，才按固定域映射把任务委派给注册表中带只读工具的
Agent（经 ToolRegistry 执行），并强制角色白名单、工具白名单、最大委派
次数、深度 1 与总时间预算。任何委派不可用都抛 SupervisorNotDelegable，
由运行时适配层回退既有 QA Core 处理。
"""

from __future__ import annotations

from datetime import UTC, datetime
from time import perf_counter

from app.ai_metrics import ai_runtime_metrics
from app.memory import (
    EXPENSE_PATTERN,
    LEAD_PATTERN,
    ORDER_PATTERN,
    PRODUCT_PATTERN,
    REFUND_PATTERN,
    ConversationMemory,
)
from app.multi_agent_control_plane import (
    ALLOWED_READ_ONLY_TOOLS,
    AgentDefinition,
    AgentRole,
    Intent,
    LocalMultiAgentControlPlane,
)
from app.multi_agent_engine import (
    ExecutionOutcome,
    ExecutionTrace,
    FixedGraphExecutionEngine,
    MultiAgentRouteNotRegistered,
    StepArtifact,
)
from app.observability import log_event
from app.routing import RouteDecision
from app.service import AssistantResult
from app.tool_registry import ToolAccessContext, ToolRegistry

SUPERVISOR_CONTRACT_VERSION = "multi-agent-supervisor-v1"
MAX_DELEGATION_DEPTH = 1
MAX_DELEGATIONS_PER_RUN = 4
MAX_TOTAL_MS = 15_000
ALLOWED_DELEGATION_ROLES = frozenset({AgentRole.EVIDENCE_SPECIALIST, AgentRole.GUARD})

# 路由域 → 注册表工具：只读、固定，不允许任意 Agent 选择。
# 阶段 14：域单据快照查询纳入委派；域指标/趋势刻意不映射（指标由各自的
# registered 固定图执行，未注册时回退 QA Core，避免零售指标工具被误用）。
_DOMAIN_TOOLS: dict[Intent, str] = {
    Intent.PRODUCT_QUERY: "get_product",
    Intent.ORDER_QUERY: "get_order_snapshot",
    Intent.STRUCTURED_METRIC: "query_metric",
    Intent.RAG_DOCUMENT: "search_authorized_knowledge",
    Intent.EXPENSE_QUERY: "get_expense_snapshot",
    Intent.LEAD_QUERY: "get_lead_snapshot",
    Intent.REFUND_QUERY: "get_refund_snapshot",
}


class SupervisorNotDelegable(RuntimeError):
    """没有可委派路径；调用方回退既有 QA Core 处理。"""


class SupervisorExecutionEngine:
    """Supervisor 运行时：固定图优先 + 受限委派；策略默认最保守。"""

    runtime_name = "multi_agent_supervisor"
    runtime_ref = SUPERVISOR_CONTRACT_VERSION

    def __init__(
        self,
        *,
        control_plane: LocalMultiAgentControlPlane,
        fixed_engine: FixedGraphExecutionEngine,
        tool_registry: ToolRegistry,
        memory: ConversationMemory,
        recorder=None,
    ) -> None:
        self._control_plane = control_plane
        self._fixed_engine = fixed_engine
        self._tool_registry = tool_registry
        self._memory = memory
        self._recorder = recorder

    def run(self, *, session_id: str, question: str) -> ExecutionOutcome:
        """固定图优先；未注册路由进入受限委派，委派不可用则回退信号。"""
        started_at = perf_counter()
        try:
            outcome = self._fixed_engine.run(session_id=session_id, question=question)
        except MultiAgentRouteNotRegistered as unregistered:
            return self._delegate(session_id, question, unregistered.intent, started_at)
        if self._recorder is not None:
            self._recorder.save(outcome)
        return outcome

    def _delegate(
        self,
        session_id: str,
        question: str,
        intent: Intent,
        started_at: float,
    ) -> ExecutionOutcome:
        """受限委派：域映射 → 注册表 Agent → ToolRegistry 单步只读执行。"""
        if intent not in _DOMAIN_TOOLS:
            raise SupervisorNotDelegable(f"{intent.value}:UNMAPPED_DOMAIN")
        tool_name = _DOMAIN_TOOLS[intent]
        if tool_name not in ALLOWED_READ_ONLY_TOOLS:
            raise SupervisorNotDelegable("TOOL_NOT_ALLOWED")
        agent = self._agent_for_tool(tool_name)
        if agent is None:
            raise SupervisorNotDelegable("NO_DELEGATION_AGENT")
        arguments = self._arguments_for(intent, question)
        if arguments is None:
            raise SupervisorNotDelegable("ARGUMENT_NOT_RESOLVABLE")
        if (perf_counter() - started_at) * 1000 > MAX_TOTAL_MS:
            raise SupervisorNotDelegable("SUPERVISOR_BUDGET_EXCEEDED")

        step_started = perf_counter()
        result = self._tool_registry.execute(
            tool_name,
            arguments,
            context=ToolAccessContext(actor_role="owner", read_only=True),
        )
        elapsed_ms = round((perf_counter() - step_started) * 1000)
        summary = _safe_tool_summary(result, tool_name)
        if summary is None:
            raise SupervisorNotDelegable("TOOL_RESULT_UNSUCCESSFUL")

        answer = f"已通过 {agent.agent_key} 委派 {tool_name} 取得受控结果。{summary}"
        self._memory.record(session_id, question, answer)
        ai_runtime_metrics.record_query_completed(degraded=False)
        log_event(
            "agent.supervisor_delegated",
            component="supervisor",
            agent_key=agent.agent_key,
            tool_name=tool_name,
            elapsed_ms=elapsed_ms,
            outcome="success",
        )
        trace = ExecutionTrace(
            workflow_key="supervisor-delegation",
            workflow_version="v1",
            route_intent=intent,
            reason_code=None,
            execution_mode="supervisor_delegation",
            answer_mode="supervised_tool",
            steps=(
                StepArtifact(
                    step_key="delegate",
                    agent_key=agent.agent_key,
                    status="ok",
                    elapsed_ms=elapsed_ms,
                ),
            ),
            total_elapsed_ms=round((perf_counter() - started_at) * 1000),
            completed_at=datetime.now(UTC),
        )
        decision = RouteDecision(
            intent=intent,
            confidence=0.95,
            reason="Supervisor 受控委派：固定路由域匹配注册表只读 Agent。",
            reason_code="SUPERVISOR_DELEGATED",
        )
        result_value = AssistantResult(
            answer=answer,
            sources=[],
            decision=decision,
            session_id=session_id,
            resolved_question=question,
            answer_mode="supervised_tool",
        )
        outcome = ExecutionOutcome(result=result_value, trace=trace)
        if self._recorder is not None:
            self._recorder.save(outcome)
        return outcome

    def _agent_for_tool(self, tool_name: str) -> AgentDefinition | None:
        for agent in self._control_plane.list_agents():
            if (
                agent.role in ALLOWED_DELEGATION_ROLES
                and not agent.can_write
                and tool_name in agent.tool_names
            ):
                return agent
        return None

    @staticmethod
    def _arguments_for(intent: Intent, question: str) -> dict | None:
        normalized = question.strip().lower()
        if intent is Intent.PRODUCT_QUERY:
            match = PRODUCT_PATTERN.search(normalized)
            if match is None:
                return None
            return {"product_id": match.group(0).upper()}
        if intent is Intent.ORDER_QUERY:
            match = ORDER_PATTERN.search(normalized)
            if match is None:
                return None
            return {"order_id": match.group(0).upper()}
        # 阶段 14：域单据编号 → 快照工具参数（EXP/LEAD/RFD 模式与路由层同源）
        if intent is Intent.EXPENSE_QUERY:
            match = EXPENSE_PATTERN.search(normalized)
            if match is None:
                return None
            return {"expense_id": match.group(0).upper()}
        if intent is Intent.LEAD_QUERY:
            match = LEAD_PATTERN.search(normalized)
            if match is None:
                return None
            return {"lead_id": match.group(0).upper()}
        if intent is Intent.REFUND_QUERY:
            match = REFUND_PATTERN.search(normalized)
            if match is None:
                return None
            return {"refund_id": match.group(0).upper()}
        return None


def _safe_tool_summary(result, tool_name: str) -> str | None:
    """把工具结果收敛为一行安全摘要；失败返回 None。"""
    if not result.success:
        return None
    data = result.data or {}
    if tool_name == "get_product" and isinstance(data, dict):
        name = data.get("name")
        price = data.get("price")
        stock = data.get("stock")
        status = data.get("status")
        return (
            f"商品：{name or '未命名'}；价格：{price if price is not None else '不可用'}；"
            f"库存：{stock if stock is not None else '不可用'}；状态：{status or '不可用'}。"
        )
    if tool_name == "get_order_snapshot" and isinstance(data, dict):
        return "订单处理快照已返回受控字段；详情以来源展示为准。"
    if tool_name in {"get_expense_snapshot", "get_lead_snapshot", "get_refund_snapshot"}:
        kind_label = str(data.get("kind_label") or "单据")
        return f"{kind_label}快照已返回受控字段；详情以来源系统展示为准。"
    return "已返回受控结果；字段范围以工具合同为准。"
