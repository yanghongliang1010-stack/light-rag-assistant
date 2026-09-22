# =============================================================================
# QA Core 模块说明：backend/app/supervisor_engine.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""受控 Supervisor 模式：固定图优先，受限规则委派其后。

Supervisor 不做自由模型规划。它先尝试已注册固定图；仅当请求路由没有
registered 工作流时，才按固定域映射把任务委派给注册表中带只读工具的
Agent（经 ToolRegistry 执行），并强制角色白名单、工具白名单、最大委派
次数、深度 1 与总时间预算。任何委派不可用都抛 SupervisorNotDelegable，
由运行时适配层回退既有 QA Core 处理。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from threading import Event
from time import perf_counter

from app.agent_execution_policy import AgentExecutionPolicyError, AgentExecutionPolicyResolver
from app.ai_metrics import ai_runtime_metrics
from app.execution_identity import idempotency_ref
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
from app.routing import RouteDecision, route_question
from app.service import AssistantResult
from app.tool_registry import ToolRegistry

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
    Intent.INVENTORY_QUERY: "list_inventory",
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
        self._policy_resolver = AgentExecutionPolicyResolver(control_plane)

    def run(
        self,
        *,
        session_id: str,
        question: str,
        prefer_tool_delegation: bool = False,
        cancellation: Event | None = None,
        idempotency_key: str | None = None,
    ) -> ExecutionOutcome:
        """固定图优先；Pi 降级时可显式优先受控 ToolRegistry 委派。

        ``prefer_tool_delegation`` 仅用于 Pi 的可恢复失败接管。这样页面展示的
        “本轮实际调用”与回答证据同源，不会把固定图内部快照伪装成工具调用。
        """
        started_at = perf_counter()
        resolved_question = self._memory.resolve(session_id, question)
        if prefer_tool_delegation:
            return self._delegate(
                session_id,
                question,
                route_question(resolved_question).intent,
                started_at,
                resolved_question=resolved_question,
                idempotency_key=idempotency_key,
            )
        try:
            outcome = self._fixed_engine.run(
                session_id=session_id,
                question=question,
                cancellation=cancellation,
                idempotency_key=idempotency_key,
            )
        except MultiAgentRouteNotRegistered as unregistered:
            return self._delegate(
                session_id,
                question,
                unregistered.intent,
                started_at,
                resolved_question=resolved_question,
                idempotency_key=idempotency_key,
            )
        # 固定图自身已在构造时持有同一记录器并保存 outcome；这里不能再次写入，
        # 否则一次真实运行会产生两条相同轨迹。仅 Supervisor 委派路径由 _delegate 写入。
        return outcome

    def _delegate(
        self,
        session_id: str,
        question: str,
        intent: Intent,
        started_at: float,
        *,
        resolved_question: str,
        idempotency_key: str | None,
    ) -> ExecutionOutcome:
        """受限委派：域映射 → 注册表 Agent → ToolRegistry 单步只读执行。"""
        if intent is Intent.PRODUCT_ANALYSIS:
            return self._delegate_product_analysis(
                session_id,
                question,
                resolved_question,
                started_at,
                idempotency_key=idempotency_key,
            )
        if intent not in _DOMAIN_TOOLS:
            raise SupervisorNotDelegable(f"{intent.value}:UNMAPPED_DOMAIN")
        tool_name = _DOMAIN_TOOLS[intent]
        if tool_name not in ALLOWED_READ_ONLY_TOOLS:
            raise SupervisorNotDelegable("TOOL_NOT_ALLOWED")
        agent = self._agent_for_tool(tool_name)
        if agent is None:
            raise SupervisorNotDelegable("NO_DELEGATION_AGENT")
        arguments = self._arguments_for(intent, resolved_question)
        if arguments is None:
            raise SupervisorNotDelegable("ARGUMENT_NOT_RESOLVABLE")
        if (perf_counter() - started_at) * 1000 > MAX_TOTAL_MS:
            raise SupervisorNotDelegable("SUPERVISOR_BUDGET_EXCEEDED")
        try:
            policy = self._policy_resolver.resolve_for_agent(
                agent.agent_key, intent=intent, required_tools=(tool_name,)
            )
        except AgentExecutionPolicyError as error:
            raise SupervisorNotDelegable(str(error)) from error

        step_started = perf_counter()
        result = self._tool_registry.execute(
            tool_name,
            arguments,
            context=policy.tool_context(),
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
                    step_key=tool_name,
                    agent_key=agent.agent_key,
                    status="ok",
                    elapsed_ms=elapsed_ms,
                    tool_name=tool_name,
                ),
            ),
            total_elapsed_ms=round((perf_counter() - started_at) * 1000),
            completed_at=datetime.now(UTC),
            idempotency_ref=idempotency_ref(idempotency_key),
            policy_ref=policy.policy_ref,
            skill_revisions=policy.skill_revisions,
            tool_elapsed_ms=elapsed_ms,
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
            resolved_question=resolved_question,
            tool_name=tool_name,
            answer_mode="supervised_tool",
            execution_agent_key=policy.agent_key,
            execution_workflow_key=policy.workflow_key,
            execution_policy_ref=policy.policy_ref,
        )
        outcome = ExecutionOutcome(result=result_value, trace=trace)
        if self._recorder is not None:
            run_id = self._recorder.save(outcome)
            outcome = replace(outcome, result=replace(outcome.result, agent_run_id=run_id))
        return outcome

    def _delegate_product_analysis(
        self,
        session_id: str,
        question: str,
        resolved_question: str,
        started_at: float,
        *,
        idempotency_key: str | None,
    ) -> ExecutionOutcome:
        """商品经营分析固定调用商品资料与经营快照，避免主路径回退而丢失轨迹。"""
        tool_names = ("get_product", "get_product_performance")
        agent = self._agent_for_tools(tool_names)
        if agent is None:
            raise SupervisorNotDelegable("NO_PRODUCT_ANALYSIS_AGENT")
        arguments = self._arguments_for(Intent.PRODUCT_QUERY, resolved_question)
        if arguments is None:
            raise SupervisorNotDelegable("ARGUMENT_NOT_RESOLVABLE")
        try:
            policy = self._policy_resolver.resolve_for_agent(
                agent.agent_key, intent=Intent.PRODUCT_ANALYSIS, required_tools=tool_names
            )
        except AgentExecutionPolicyError as error:
            raise SupervisorNotDelegable(str(error)) from error
        steps: list[StepArtifact] = []
        results = {}
        for tool_name in tool_names:
            step_started = perf_counter()
            tool_result = self._tool_registry.execute(
                tool_name,
                arguments,
                context=policy.tool_context(),
            )
            elapsed_ms = round((perf_counter() - step_started) * 1000)
            if not tool_result.success or not isinstance(tool_result.data, dict):
                raise SupervisorNotDelegable(f"{tool_name}:TOOL_RESULT_UNSUCCESSFUL")
            results[tool_name] = tool_result.data
            steps.append(
                StepArtifact(
                    step_key=tool_name,
                    agent_key=agent.agent_key,
                    status="ok",
                    elapsed_ms=elapsed_ms,
                    tool_name=tool_name,
                )
            )
        product = results["get_product"]
        performance = results["get_product_performance"]
        answer = (
            f"基于 {agent.agent_key} 读取的商品资料与经营快照，"
            f"{product.get('product_id')} {product.get('name')} 当前价格 {product.get('price')} 元、"
            f"公开合成库存 {product.get('stock')}、状态 {product.get('status')}；"
            f"{performance.get('business_date_start')} 至 {performance.get('business_date_end')} 已支付"
            f" {performance.get('paid_sales_quantity')} 件、{performance.get('paid_sales_amount')} "
            f"{performance.get('currency')}；曝光 {performance.get('impressions')}、商品页访问 "
            f"{performance.get('product_page_visits')}、加购 {performance.get('add_to_cart_count')}、"
            f"已支付订单 {performance.get('paid_order_count')}，访问到支付订单转化率 "
            f"{performance.get('visit_to_paid_order_rate')}，聚合毛利 "
            f"{performance.get('gross_profit_amount')} {performance.get('currency')}。\n\n"
            "建议：\n"
            "1. 分别测试通勤降噪与办公双设备连接两组卖点素材；\n"
            "2. 在详情页或直播中用短场景演示验证卖点，并按同一周期记录访问到支付订单、加购到支付订单、销量与销售额；\n"
            "3. 同步关注公开合成库存与聚合毛利，低库存时优先调整投放节奏；判断投产、竞品价格或退款原因仍需补充相应事实。\n\n"
            f"数据版本：{performance.get('data_version_key')}；以上仅基于公开合成 Mock 数据。"
        )
        self._memory.record(
            session_id,
            question,
            answer,
            product_id=str(product.get("product_id") or arguments["product_id"]),
        )
        ai_runtime_metrics.record_query_completed(degraded=False)
        trace = ExecutionTrace(
            workflow_key="supervisor-product-analysis",
            workflow_version="v1",
            route_intent=Intent.PRODUCT_ANALYSIS,
            reason_code="SUPERVISOR_PRODUCT_ANALYSIS",
            execution_mode="supervisor_delegation",
            answer_mode="product_analysis",
            steps=tuple(steps),
            total_elapsed_ms=round((perf_counter() - started_at) * 1000),
            completed_at=datetime.now(UTC),
            idempotency_ref=idempotency_ref(idempotency_key),
            policy_ref=policy.policy_ref,
            skill_revisions=policy.skill_revisions,
            tool_elapsed_ms=sum(step.elapsed_ms for step in steps),
        )
        decision = RouteDecision(
            intent=Intent.PRODUCT_ANALYSIS,
            confidence=0.95,
            reason="Supervisor 受控商品经营分析：固定读取商品资料与商品级经营快照。",
            reason_code="SUPERVISOR_PRODUCT_ANALYSIS",
        )
        outcome = ExecutionOutcome(
            result=AssistantResult(
                answer=answer,
                sources=[],
                decision=decision,
                session_id=session_id,
                resolved_question=resolved_question,
                tool_name="get_product",
                tool_names=tool_names,
                answer_mode="product_analysis",
                execution_agent_key=policy.agent_key,
                execution_workflow_key=policy.workflow_key,
                execution_policy_ref=policy.policy_ref,
            ),
            trace=trace,
        )
        log_event(
            "agent.supervisor_product_analysis",
            component="supervisor",
            agent_key=agent.agent_key,
            outcome="success",
        )
        if self._recorder is not None:
            run_id = self._recorder.save(outcome)
            outcome = replace(outcome, result=replace(outcome.result, agent_run_id=run_id))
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

    def _agent_for_tools(self, tool_names: tuple[str, ...]) -> AgentDefinition | None:
        for agent in self._control_plane.list_agents():
            if (
                agent.role in ALLOWED_DELEGATION_ROLES
                and not agent.can_write
                and all(tool_name in agent.tool_names for tool_name in tool_names)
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
        if intent is Intent.INVENTORY_QUERY:
            return {}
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
    if tool_name == "list_inventory" and isinstance(data, dict):
        items = data.get("items")
        if isinstance(items, list) and items:
            entries = [
                f"{item.get('product_id')} {item.get('name')}（库存 {item.get('stock')}）"
                for item in items
                if isinstance(item, dict)
            ]
            if entries:
                return f"当前有库存商品：{'；'.join(entries)}。"
        return "当前公开合成库存快照中没有可列出的有库存商品。"
    if tool_name == "get_order_snapshot" and isinstance(data, dict):
        return "订单处理快照已返回受控字段；详情以来源展示为准。"
    if tool_name in {
        "get_expense_snapshot",
        "get_lead_snapshot",
        "get_refund_snapshot",
    } and isinstance(data, dict):
        kind_label = str(data.get("kind_label") or "单据")
        fields = data.get("fields")
        if isinstance(fields, list):
            entries = [
                f"{field['label']}={field['value']}"
                for field in fields
                if isinstance(field, dict)
                and isinstance(field.get("label"), str)
                and field["label"].strip()
                and field.get("value") is not None
            ]
            if entries:
                return f"{kind_label}快照：{'；'.join(entries)}。"
        return f"{kind_label}快照已返回受控字段；详情以来源系统展示为准。"
    return "已返回受控结果；字段范围以工具合同为准。"
