# =============================================================================
# QA Core 模块说明：backend/app/multi_agent_engine.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""可执行固定图多 Agent 编排：三条只读路线、证据守卫与本地降级。

执行引擎只采用已发布（registered）工作流；请求路由没有已注册工作流时
抛 ``MultiAgentRouteNotRegistered``，由运行时适配层回退既有 QA Core
处理，保证默认聊天行为不变。证据步骤全部走既有受控服务；可选 Composer
未启用时混合路线只返回本地双证据，不组织经营结论。
"""

from __future__ import annotations

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from threading import Event
from time import perf_counter
from typing import Mapping, Protocol

from app.agent_execution_policy import AgentExecutionPolicyError, AgentExecutionPolicyResolver
from app.agent_guards import EvidenceGuard, OutputGuard
from app.agent_skill_registry import runtime_rules_enforceable
from app.ai_metrics import ai_runtime_metrics
from app.authorized_rag import AuthorizedRagError, AuthorizedRagResult, RagEvidence
from app.domain_snapshots import (
    DomainSnapshotResult,
    DomainSnapshotService,
    render_snapshot_result,
)
from app.evidence_boundary import (
    mixed_error_boundary,
    rag_error_boundary,
    structured_error_boundary,
    unavailable_boundary,
)
from app.execution_identity import idempotency_ref
from app.memory import (
    EXPENSE_PATTERN,
    LEAD_PATTERN,
    REFUND_PATTERN,
    ConversationMemory,
)
from app.mixed_analysis import render_evidence_only_bundle
from app.multi_agent_control_plane import (
    DefinitionState,
    Intent,
    LocalMultiAgentControlPlane,
    WorkflowDefinition,
    WorkflowStepDefinition,
)
from app.observability import log_event
from app.routing import TREND_RANGE_PATTERN, RouteDecision, route_question
from app.service import (
    AssistantResult,
    _asks_aftersales_rules,
)
from app.structured_metrics import (
    ControlledMetricQueryService,
    MetricEvidence,
    MetricQueryResult,
    StructuredMetricError,
    plan_structured_metric_question,
    render_metric_query_result,
    render_trend_query_result,
)
from app.tool_registry import ToolRegistry, ToolResult

ENGINE_CONTRACT_VERSION = "multi-agent-fixed-graph-v1"
DEFAULT_TOTAL_DEADLINE_SECONDS = 20.0
MAX_PARALLEL_STEPS = 4
_RETRYABLE_STEP_REASONS = frozenset(
    {"STEP_TIMEOUT", "STEP_EXECUTION_UNAVAILABLE", "TOOL_EXECUTION_UNAVAILABLE"}
)

_AFTERSALES_RULE_REASON = "MISSING_AUTHORIZED_AFTERSALES_RULES"


def _knowledge_query_for_route(resolved: str) -> str:
    """混合问答只把显式“参考资料”子句交给 RAG，避免指标词造成伪相关。"""
    for marker in ("并参考", "参考"):
        if marker in resolved:
            suffix = resolved.split(marker, maxsplit=1)[1].strip(" ：:，,。？?")
            if suffix:
                return suffix
    return resolved


@dataclass(frozen=True)
class StepArtifact:
    """单步结果的安全摘要：不携带问题、工具参数、正文或订单明细。"""

    step_key: str
    agent_key: str
    status: str  # ok | failed | skipped
    elapsed_ms: int
    reason_code: str | None = None
    metric_result: MetricQueryResult | None = None
    rag_result: AuthorizedRagResult | None = None
    bundle_ok: bool | None = None
    snapshot_result: DomainSnapshotResult | None = None
    composed_answer: str | None = None
    tool_name: str | None = None
    retry_count: int = 0


@dataclass(frozen=True)
class ExecutionTrace:
    """单次运行的安全轨迹：步骤摘要与元数据，无业务正文。"""

    workflow_key: str
    workflow_version: str
    route_intent: Intent
    reason_code: str
    execution_mode: str
    answer_mode: str
    steps: tuple[StepArtifact, ...]
    total_elapsed_ms: int
    completed_at: datetime
    runtime_ref: str = ENGINE_CONTRACT_VERSION
    parent_run_id: str | None = None
    idempotency_ref: str | None = None
    release_ref: str | None = None
    policy_ref: str | None = None
    skill_revisions: tuple[str, ...] = ()
    tool_elapsed_ms: int = 0
    retry_count: int = 0
    model_latency_ms: int | None = None
    token_status: str = "unknown"
    cost_status: str = "unknown"
    degraded_path: str | None = None


@dataclass(frozen=True)
class ExecutionOutcome:
    """执行结果：统一 AssistantResult 与安全轨迹。"""

    result: AssistantResult
    trace: ExecutionTrace


class ExplanationComposer(Protocol):
    """可选解释组织器；无工具权限，只接收已通过校验的证据。"""

    def compose(
        self, question: str, metric: MetricQueryResult, rag: AuthorizedRagResult
    ) -> str: ...


class DeterministicEvidenceComposer:
    """默认本地 Composer：只组织已通过 Guard 的两类证据，不调用模型。"""

    def compose(self, question: str, metric: MetricQueryResult, rag: AuthorizedRagResult) -> str:
        del question
        return render_evidence_only_bundle(_EvidenceView(metric_result=metric, rag_result=rag))


class RunRecorder(Protocol):
    """运行轨迹持久化的最小契约；实现方负责白名单与原子写入。"""

    def save(self, outcome: ExecutionOutcome) -> str: ...


class WorkflowReleaseSelector(Protocol):
    """仅为固定图提供会话稳定的候选版本选择，不授予工具权限。"""

    def workflow_for(
        self,
        *,
        intent: Intent,
        session_id: str,
        fallback: WorkflowDefinition | None,
    ) -> WorkflowDefinition | None: ...


class AgentReleaseSelector(Protocol):
    """为当前会话临时组合已批准 Agent 候选，不改变长期控制面。"""

    def control_plane_for_session(
        self,
        *,
        fallback: LocalMultiAgentControlPlane,
        session_id: str,
    ) -> tuple[LocalMultiAgentControlPlane, str | None]: ...


class MultiAgentRouteNotRegistered(RuntimeError):
    """请求路由没有已注册工作流；运行时回退既有 QA Core 处理。"""

    def __init__(self, intent: Intent, reason_code: str) -> None:
        super().__init__(f"{intent.value}:{reason_code}")
        self.intent = intent
        self.reason_code = reason_code


class FixedGraphExecutionEngine:
    """按已注册工作流调度步骤；非模型证据失败即终止，模型失败仅本地降级。"""

    runtime_name = "multi_agent_fixed_graph"
    runtime_ref = ENGINE_CONTRACT_VERSION

    def __init__(
        self,
        *,
        control_plane: LocalMultiAgentControlPlane,
        structured_metrics: ControlledMetricQueryService | None,
        authorized_rag: object | None,
        memory: ConversationMemory,
        composer: ExplanationComposer | None = None,
        run_recorder: RunRecorder | None = None,
        # 阶段 14：财务/CRM 指标服务与域单据快照服务
        finance_metrics: ControlledMetricQueryService | None = None,
        crm_metrics: ControlledMetricQueryService | None = None,
        snapshot_services: Mapping[str, DomainSnapshotService] | None = None,
        release_selector: WorkflowReleaseSelector | None = None,
        agent_release_selector: AgentReleaseSelector | None = None,
        tool_registry: ToolRegistry | None = None,
        total_deadline_seconds: float = DEFAULT_TOTAL_DEADLINE_SECONDS,
    ) -> None:
        self._control_plane = control_plane
        self._structured_metrics = structured_metrics
        self._authorized_rag = authorized_rag
        self._memory = memory
        if total_deadline_seconds <= 0:
            raise ValueError("WORKFLOW_TOTAL_DEADLINE_INVALID")
        self._composer = composer or DeterministicEvidenceComposer()
        self._run_recorder = run_recorder
        self._finance_metrics = finance_metrics
        self._crm_metrics = crm_metrics
        self._snapshot_services = snapshot_services or {}
        self._release_selector = release_selector
        self._agent_release_selector = agent_release_selector
        # 运行时由 app.main 注入同一份 Pi/Supervisor Tool Gateway。None 仅保留给
        # 旧的纯单元夹具，生产构建不允许绕过 Gateway。
        self._tool_registry = tool_registry
        self._total_deadline_seconds = total_deadline_seconds
        self._evidence_guard = EvidenceGuard()
        self._output_guard = OutputGuard(self._evidence_guard)
        self._policy_resolver = AgentExecutionPolicyResolver(control_plane)

    def registered_workflow_for(
        self, intent: Intent, *, session_id: str | None = None
    ) -> WorkflowDefinition | None:
        """只返回该路由已发布（registered）的工作流；草稿不可执行。"""
        workflow, _ = self._selected_workflow_for(intent, session_id=session_id)
        return workflow

    def _selected_workflow_for(
        self, intent: Intent, *, session_id: str | None = None
    ) -> tuple[WorkflowDefinition | None, str | None]:
        """同时解析工作流与灰度发布引用，避免轨迹丢失实际运行版本来源。"""
        fallback: WorkflowDefinition | None = None
        for workflow in self._control_plane.list_workflows():
            if intent in workflow.route_intents:
                if workflow.state is DefinitionState.REGISTERED:
                    fallback = workflow
                break
        if self._release_selector is not None and session_id:
            selection_for = getattr(self._release_selector, "selection_for", None)
            if callable(selection_for):
                selection = selection_for(intent=intent, session_id=session_id, fallback=fallback)
                return selection.workflow, selection.release_ref
            return (
                self._release_selector.workflow_for(
                    intent=intent,
                    session_id=session_id,
                    fallback=fallback,
                ),
                None,
            )
        return fallback, None

    def run(
        self,
        *,
        session_id: str,
        question: str,
        cancellation: Event | None = None,
        idempotency_key: str | None = None,
    ) -> ExecutionOutcome:
        """执行一次固定图；未注册路由抛 MultiAgentRouteNotRegistered。"""
        started_at = perf_counter()
        completed_at = datetime.now(UTC)
        safe_idempotency_ref = idempotency_ref(idempotency_key)
        resolved = self._memory.resolve(session_id, question)
        decision = route_question(resolved)
        workflow, release_ref = self._selected_workflow_for(decision.intent, session_id=session_id)
        if workflow is None:
            raise MultiAgentRouteNotRegistered(decision.intent, decision.reason_code)
        selected_control_plane = self._control_plane
        agent_release_ref: str | None = None
        if self._agent_release_selector is not None:
            selected_control_plane, agent_release_ref = (
                self._agent_release_selector.control_plane_for_session(
                    fallback=self._control_plane,
                    session_id=session_id,
                )
            )
        policy_resolver = AgentExecutionPolicyResolver(selected_control_plane)
        try:
            policy = policy_resolver.resolve_for_intent(decision.intent)
            self._preflight_workflow_skill_policies(workflow, decision.intent)
        except AgentExecutionPolicyError as error:
            raise MultiAgentRouteNotRegistered(decision.intent, str(error)) from error
        artifacts = self._run_steps(
            workflow,
            resolved,
            decision.intent,
            cancellation=cancellation,
        )
        result = self._assemble_result(
            session_id=session_id,
            question=question,
            resolved=resolved,
            decision=decision,
            workflow=workflow,
            artifacts=artifacts,
        )
        result, artifacts = self._finalize_output_guard(
            result=result,
            artifacts=artifacts,
            decision=decision,
            session_id=session_id,
            question=question,
            resolved=resolved,
        )
        result = replace(
            result,
            execution_agent_key=policy.agent_key,
            execution_workflow_key=workflow.workflow_key,
            execution_policy_ref=policy.policy_ref,
        )
        # 所有成功、降级与 Guard 拒答均只在此处写一次会话状态，避免未通过
        # Output Guard 的原始答案进入后续短期上下文。
        self._memory.record(session_id, question, result.answer)
        if result.rag_evidence is not None:
            ai_runtime_metrics.record_rag_result(has_sources=bool(result.sources))
        ai_runtime_metrics.record_query_completed(degraded=result.degraded_reason is not None)
        ordered_artifacts = tuple(artifacts[step.step_key] for step in workflow.steps)
        outcome = ExecutionOutcome(
            result=result,
            trace=ExecutionTrace(
                workflow_key=workflow.workflow_key,
                workflow_version=workflow.version,
                route_intent=decision.intent,
                reason_code=result.degraded_reason or decision.reason_code,
                execution_mode="fixed_graph",
                answer_mode=result.answer_mode,
                steps=ordered_artifacts,
                total_elapsed_ms=round((perf_counter() - started_at) * 1000),
                completed_at=completed_at,
                idempotency_ref=safe_idempotency_ref,
                release_ref=release_ref or agent_release_ref,
                policy_ref=policy.policy_ref,
                skill_revisions=policy.skill_revisions,
                tool_elapsed_ms=sum(
                    step.elapsed_ms for step in ordered_artifacts if step.tool_name is not None
                ),
                retry_count=sum(step.retry_count for step in ordered_artifacts),
                degraded_path=result.degraded_reason,
            ),
        )
        log_event(
            "agent.turn_completed",
            component="multi_agent",
            workflow_key=workflow.workflow_key,
            answer_mode=result.answer_mode,
            outcome="failed" if result.degraded_reason else "success",
        )
        if self._run_recorder is not None:
            run_id = self._run_recorder.save(outcome)
            outcome = replace(outcome, result=replace(outcome.result, agent_run_id=run_id))
        return outcome

    def _run_steps(
        self,
        workflow: WorkflowDefinition,
        resolved: str,
        intent: Intent,
        *,
        cancellation: Event | None = None,
    ) -> dict[str, StepArtifact]:
        """按 DAG 执行就绪层：同层并行、依赖 fan-in、总预算与取消语义。

        Python 线程不能安全强杀正在执行的第三方调用，因此总预算到期会取消尚未
        启动的节点、阻止任何后续节点并把已超时节点标为取消；每个节点仍保留自身
        有界超时，避免把仍在收尾的调用伪装为成功。
        """
        started_at = perf_counter()
        deadline_at = started_at + self._total_deadline_seconds
        remaining = {step.step_key: step for step in workflow.steps}
        completed: dict[str, StepArtifact] = {}
        in_flight: dict[object, WorkflowStepDefinition] = {}
        cancellation = cancellation or Event()
        pool = ThreadPoolExecutor(max_workers=min(MAX_PARALLEL_STEPS, len(workflow.steps)))
        try:
            while remaining or in_flight:
                self._mark_dependency_blocked(remaining=remaining, completed=completed)
                if cancellation.is_set():
                    self._cancel_for_request(
                        remaining=remaining,
                        in_flight=in_flight,
                        completed=completed,
                    )
                    break
                budget_left = deadline_at - perf_counter()
                if budget_left <= 0:
                    self._cancel_for_budget(
                        remaining=remaining,
                        in_flight=in_flight,
                        completed=completed,
                        cancellation=cancellation,
                    )
                    break

                ready = [
                    step
                    for step in workflow.steps
                    if step.step_key in remaining
                    and all(
                        dependency in completed
                        and completed[dependency].status in {"ok", "skipped"}
                        for dependency in step.depends_on
                    )
                ]
                for step in ready:
                    remaining.pop(step.step_key)
                    in_flight[
                        pool.submit(
                            self._run_step_with_timeout,
                            step,
                            resolved,
                            dict(completed),
                            intent,
                            deadline_at,
                            cancellation,
                        )
                    ] = step

                if not in_flight:
                    if remaining:
                        # 注册表已拒绝环；这条是运行时防御，避免无声挂起。
                        for step in remaining.values():
                            completed[step.step_key] = StepArtifact(
                                step.step_key,
                                step.agent_key,
                                "failed" if step.required else "skipped",
                                0,
                                reason_code="STEP_DEPENDENCY_UNRESOLVABLE",
                            )
                        remaining.clear()
                    continue

                budget_left = deadline_at - perf_counter()
                done, _ = wait(
                    tuple(in_flight),
                    # 使用小轮询窗口响应浏览器取消；仍受总预算限制，不能延长执行。
                    timeout=min(max(budget_left, 0.001), 0.05),
                    return_when=FIRST_COMPLETED,
                )
                if not done:
                    if cancellation.is_set():
                        self._cancel_for_request(
                            remaining=remaining,
                            in_flight=in_flight,
                            completed=completed,
                        )
                        break
                    if perf_counter() < deadline_at:
                        continue
                    self._cancel_for_budget(
                        remaining=remaining,
                        in_flight=in_flight,
                        completed=completed,
                        cancellation=cancellation,
                    )
                    break
                for future in done:
                    step = in_flight.pop(future)
                    try:
                        completed[step.step_key] = future.result()
                    except Exception:
                        completed[step.step_key] = StepArtifact(
                            step.step_key,
                            step.agent_key,
                            "failed",
                            0,
                            reason_code="STEP_EXECUTION_UNAVAILABLE",
                        )
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        return {step.step_key: completed[step.step_key] for step in workflow.steps}

    @staticmethod
    def _mark_dependency_blocked(
        *, remaining: dict[str, WorkflowStepDefinition], completed: dict[str, StepArtifact]
    ) -> None:
        for step in tuple(remaining.values()):
            if any(
                dependency in completed and completed[dependency].status == "failed"
                for dependency in step.depends_on
            ):
                completed[step.step_key] = StepArtifact(
                    step.step_key,
                    step.agent_key,
                    "failed" if step.required else "skipped",
                    0,
                    reason_code="STEP_DEPENDENCY_FAILED",
                )
                remaining.pop(step.step_key)

    @staticmethod
    def _cancel_for_budget(
        *,
        remaining: dict[str, WorkflowStepDefinition],
        in_flight: dict[object, WorkflowStepDefinition],
        completed: dict[str, StepArtifact],
        cancellation: Event,
    ) -> None:
        # 线程中的当前 I/O 不能安全强杀；显式信号保证它不会在本次预算结束后
        # 发起下一次重试或新的工具调用。
        cancellation.set()
        for future, step in tuple(in_flight.items()):
            future.cancel()
            completed[step.step_key] = StepArtifact(
                step.step_key,
                step.agent_key,
                "failed" if step.required else "skipped",
                0,
                reason_code="STEP_CANCELLED_BY_BUDGET",
            )
            in_flight.pop(future)
        for step in tuple(remaining.values()):
            completed[step.step_key] = StepArtifact(
                step.step_key,
                step.agent_key,
                "failed" if step.required else "skipped",
                0,
                reason_code="WORKFLOW_BUDGET_EXCEEDED",
            )
        remaining.clear()

    @staticmethod
    def _cancel_for_request(
        *,
        remaining: dict[str, WorkflowStepDefinition],
        in_flight: dict[object, WorkflowStepDefinition],
        completed: dict[str, StepArtifact],
    ) -> None:
        """用户停止本轮时取消待启动步骤，并阻止在途步骤的后续重试。

        Python 无法强杀第三方 I/O；在途调用可自行收尾，但不会再被本次工作流
        接收为成功结果，也不会启动后续节点。所有注册工具为只读。
        """
        for future, step in tuple(in_flight.items()):
            future.cancel()
            completed[step.step_key] = StepArtifact(
                step.step_key,
                step.agent_key,
                "failed" if step.required else "skipped",
                0,
                reason_code="STEP_CANCELLED_BY_USER",
            )
            in_flight.pop(future)
        for step in tuple(remaining.values()):
            completed[step.step_key] = StepArtifact(
                step.step_key,
                step.agent_key,
                "failed" if step.required else "skipped",
                0,
                reason_code="WORKFLOW_CANCELLED_BY_USER",
            )
        remaining.clear()

    def _run_step_with_timeout(
        self,
        step: WorkflowStepDefinition,
        resolved: str,
        completed: dict[str, StepArtifact],
        intent: Intent,
        deadline_at: float,
        cancellation: Event,
    ) -> StepArtifact:
        """在总预算内执行受控、只读步骤的有限重试。

        所有已注册工具均为只读；因此证据步骤以稳定 step key 重试不会产生
        业务写入。Guard、Composer 等默认 max_attempts=1，且拒绝、参数/权限或
        数据缺失不属于 retryable，避免把确定性结论伪装成恢复成功。
        """
        started_at = perf_counter()
        latest: StepArtifact | None = None
        for attempt_no in range(step.max_attempts):
            if cancellation.is_set():
                return StepArtifact(
                    step.step_key,
                    step.agent_key,
                    "failed",
                    round((perf_counter() - started_at) * 1000),
                    reason_code="STEP_CANCELLED_BY_USER"
                    if cancellation.is_set()
                    else "STEP_CANCELLED_BY_BUDGET",
                    retry_count=attempt_no,
                )
            remaining_seconds = deadline_at - perf_counter()
            if remaining_seconds <= 0:
                return StepArtifact(
                    step.step_key,
                    step.agent_key,
                    "failed",
                    round((perf_counter() - started_at) * 1000),
                    reason_code="WORKFLOW_BUDGET_EXCEEDED",
                    retry_count=attempt_no,
                )

            def invoke() -> StepArtifact:
                if cancellation.is_set():
                    return StepArtifact(
                        step.step_key,
                        step.agent_key,
                        "failed",
                        0,
                        reason_code="STEP_CANCELLED_BY_USER"
                        if cancellation.is_set()
                        else "STEP_CANCELLED_BY_BUDGET",
                        retry_count=attempt_no,
                    )
                return self._dispatch_step(step, resolved, completed, intent)

            pool = ThreadPoolExecutor(max_workers=1)
            try:
                future = pool.submit(invoke)
                # 总预算由外层 DAG 统一裁决。为避免“节点自身超时”和“工作流
                # 预算到期”在同一瞬间竞争，节点等待保留很小的收尾窗口，让外层
                # 先发出取消信号；这会阻断任何下一次尝试。
                artifact = future.result(
                    timeout=min(step.timeout_ms / 1000, remaining_seconds + 0.02)
                )
            except FutureTimeout:
                future.cancel()
                log_event("agent.step_timeout", component="multi_agent", step_key=step.step_key)
                artifact = StepArtifact(
                    step.step_key,
                    step.agent_key,
                    "failed",
                    round((perf_counter() - started_at) * 1000),
                    reason_code="STEP_TIMEOUT",
                )
            except Exception:
                artifact = StepArtifact(
                    step.step_key,
                    step.agent_key,
                    "failed",
                    round((perf_counter() - started_at) * 1000),
                    reason_code="STEP_EXECUTION_UNAVAILABLE",
                )
            finally:
                pool.shutdown(wait=False, cancel_futures=True)

            latest = replace(
                artifact,
                elapsed_ms=round((perf_counter() - started_at) * 1000),
                retry_count=attempt_no,
            )
            if (
                latest.status != "failed"
                or latest.reason_code not in _RETRYABLE_STEP_REASONS
                or attempt_no + 1 >= step.max_attempts
                or cancellation.is_set()
            ):
                return latest
            log_event(
                "agent.step_retrying",
                component="multi_agent",
                step_key=step.step_key,
                retry_count=attempt_no + 1,
            )
        assert latest is not None
        return latest

    def _dispatch_step(
        self,
        step: WorkflowStepDefinition,
        resolved: str,
        completed: dict[str, StepArtifact],
        intent: Intent,
    ) -> StepArtifact:
        started_at = perf_counter()
        handler = {
            "coordinator": lambda: StepArtifact(step.step_key, step.agent_key, "ok", 0),
            "metric-evidence": lambda: self._metric_evidence_step(step, resolved, intent),
            "knowledge-evidence": lambda: self._knowledge_evidence_step(step, resolved, intent),
            "evidence-guard": lambda: self._evidence_guard_step(step, completed, intent),
            "explanation-composer": lambda: self._composer_step(step, resolved, completed),
            "output-guard": lambda: self._output_guard_precheck_step(step, completed, intent),
            # 阶段 14：多业务域证据步骤
            "finance-metric-evidence": lambda: self._domain_metric_step(
                step,
                resolved,
                intent,
                service=self._finance_metrics,
                tool_name="query_finance_metric",
            ),
            "crm-metric-evidence": lambda: self._domain_metric_step(
                step, resolved, intent, service=self._crm_metrics, tool_name="query_crm_metric"
            ),
            "data-analysis-evidence": lambda: self._metric_evidence_step(step, resolved, intent),
            "finance-evidence": lambda: self._snapshot_evidence_step(
                step,
                resolved,
                intent,
                service_key="expense",
                pattern=EXPENSE_PATTERN,
                tool_name="get_expense_snapshot",
                argument_key="expense_id",
            ),
            "crm-evidence": lambda: self._snapshot_evidence_step(
                step,
                resolved,
                intent,
                service_key="lead",
                pattern=LEAD_PATTERN,
                tool_name="get_lead_snapshot",
                argument_key="lead_id",
            ),
            "refund-evidence": lambda: self._snapshot_evidence_step(
                step,
                resolved,
                intent,
                service_key="refund",
                pattern=REFUND_PATTERN,
                tool_name="get_refund_snapshot",
                argument_key="refund_id",
            ),
        }.get(step.agent_key)
        if handler is None:
            return StepArtifact(
                step.step_key, step.agent_key, "failed", 0, reason_code="UNKNOWN_AGENT_ROLE"
            )
        artifact = handler()
        return StepArtifact(
            step.step_key,
            step.agent_key,
            artifact.status,
            round((perf_counter() - started_at) * 1000),
            artifact.reason_code,
            artifact.metric_result,
            artifact.rag_result,
            artifact.bundle_ok,
            artifact.snapshot_result,
            artifact.composed_answer,
            artifact.tool_name,
            artifact.retry_count,
        )

    def _metric_evidence_step(
        self, step: WorkflowStepDefinition, resolved: str, intent: Intent
    ) -> StepArtifact:
        if self._structured_metrics is None:
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "failed",
                0,
                reason_code="METRIC_SERVICE_NOT_CONFIGURED",
            )
        return self._metric_result_for_step(
            step=step,
            resolved=resolved,
            intent=intent,
            service=self._structured_metrics,
            tool_name="query_metric",
        )

    def _domain_metric_step(
        self,
        step: WorkflowStepDefinition,
        resolved: str,
        intent: Intent,
        *,
        service: ControlledMetricQueryService | None,
        tool_name: str,
    ) -> StepArtifact:
        """财务/CRM 指标证据：域服务缺失或白名单外指标都以受控码失败。"""
        if service is None:
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "failed",
                0,
                reason_code="METRIC_SERVICE_NOT_CONFIGURED",
            )
        return self._metric_result_for_step(
            step=step,
            resolved=resolved,
            intent=intent,
            service=service,
            tool_name=tool_name,
        )

    def _metric_result_for_step(
        self,
        *,
        step: WorkflowStepDefinition,
        resolved: str,
        intent: Intent,
        service: ControlledMetricQueryService,
        tool_name: str,
    ) -> StepArtifact:
        # 未注入 Gateway 的历史单元夹具只实现 execute_question；保留该最小合同，
        # 生产路径在解析后一定经 ToolRegistry，不会走到这里。
        if self._tool_registry is None:
            try:
                result = service.execute_question(resolved)
            except (StructuredMetricError, RuntimeError) as error:
                return StepArtifact(
                    step.step_key, step.agent_key, "failed", 0, reason_code=str(error)
                )
            return StepArtifact(step.step_key, step.agent_key, "ok", 0, metric_result=result)
        try:
            plan = plan_structured_metric_question(resolved, source_system=service.source_system)
        except StructuredMetricError as error:
            return StepArtifact(step.step_key, step.agent_key, "failed", 0, reason_code=str(error))
        gateway_result = self._gateway_execute(
            step=step,
            intent=intent,
            tool_name=tool_name,
            arguments={
                "metric": plan.metric.value,
                "business_dates": [value.isoformat() for value in plan.business_dates],
            },
        )
        if isinstance(gateway_result, StepArtifact):
            return gateway_result
        if gateway_result is not None:
            artifact = gateway_result.internal_artifact
            if not isinstance(artifact, MetricQueryResult):
                return StepArtifact(
                    step.step_key,
                    step.agent_key,
                    "failed",
                    0,
                    reason_code="TOOL_EVIDENCE_CONTRACT_INVALID",
                    tool_name=tool_name,
                )
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "ok",
                0,
                metric_result=artifact,
                tool_name=tool_name,
            )
        raise AssertionError("Tool Gateway should return a result or failure artifact")

    def _snapshot_evidence_step(
        self,
        step: WorkflowStepDefinition,
        resolved: str,
        intent: Intent,
        *,
        service_key: str,
        pattern,
        tool_name: str,
        argument_key: str,
    ) -> StepArtifact:
        """域单据快照证据：编号解析失败/服务缺失/未命中都返回稳定码。"""
        service = self._snapshot_services.get(service_key)
        if service is None:
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "failed",
                0,
                reason_code="SNAPSHOT_SERVICE_NOT_CONFIGURED",
            )
        match = pattern.search(resolved)
        if match is None:
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "failed",
                0,
                reason_code="SNAPSHOT_ID_NOT_RESOLVABLE",
            )
        source_id = match.group(0).upper()
        gateway_result = self._gateway_execute(
            step=step,
            intent=intent,
            tool_name=tool_name,
            arguments={argument_key: source_id},
        )
        if isinstance(gateway_result, StepArtifact):
            return gateway_result
        if gateway_result is not None:
            artifact = gateway_result.internal_artifact
            if not isinstance(artifact, DomainSnapshotResult):
                return StepArtifact(
                    step.step_key,
                    step.agent_key,
                    "failed",
                    0,
                    reason_code="TOOL_EVIDENCE_CONTRACT_INVALID",
                    tool_name=tool_name,
                )
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "ok",
                0,
                snapshot_result=artifact,
                tool_name=tool_name,
            )
        try:
            result = service.lookup(source_id)
        except StructuredMetricError as error:
            return StepArtifact(step.step_key, step.agent_key, "failed", 0, reason_code=str(error))
        if result is None:
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "failed",
                0,
                reason_code=self._snapshot_not_found_code(service_key),
            )
        return StepArtifact(step.step_key, step.agent_key, "ok", 0, snapshot_result=result)

    @staticmethod
    def _snapshot_not_found_code(service_key: str) -> str:
        return {
            "expense": "EXPENSE_NOT_FOUND",
            "lead": "LEAD_NOT_FOUND",
            "refund": "REFUND_NOT_FOUND",
        }[service_key]

    def _knowledge_evidence_step(
        self, step: WorkflowStepDefinition, resolved: str, intent: Intent
    ) -> StepArtifact:
        if self._authorized_rag is None:
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "failed",
                0,
                reason_code="MISSING_AUTHORIZED_DOCUMENTS",
            )
        knowledge_query = _knowledge_query_for_route(resolved)
        gateway_result = self._gateway_execute(
            step=step,
            intent=intent,
            tool_name="search_authorized_knowledge",
            arguments={"question": knowledge_query},
        )
        if isinstance(gateway_result, StepArtifact):
            return gateway_result
        if gateway_result is not None:
            artifact = gateway_result.internal_artifact
            if not isinstance(artifact, AuthorizedRagResult):
                return StepArtifact(
                    step.step_key,
                    step.agent_key,
                    "failed",
                    0,
                    reason_code="TOOL_EVIDENCE_CONTRACT_INVALID",
                    tool_name="search_authorized_knowledge",
                )
            rag = artifact
        else:
            try:
                rag = self._authorized_rag.search(knowledge_query)
            except AuthorizedRagError as error:
                return StepArtifact(
                    step.step_key, step.agent_key, "failed", 0, reason_code=str(error)
                )
        try:
            sources = rag.sources
        except AuthorizedRagError as error:
            return StepArtifact(step.step_key, step.agent_key, "failed", 0, reason_code=str(error))
        if not sources:
            reason = (
                "MISSING_AUTHORIZED_AFTERSALES_RULES"
                if _asks_aftersales_rules(resolved)
                else "NO_RELEVANT_AUTHORIZED_EVIDENCE"
            )
            return StepArtifact(step.step_key, step.agent_key, "failed", 0, reason_code=reason)
        return StepArtifact(
            step.step_key,
            step.agent_key,
            "ok",
            0,
            rag_result=rag,
            tool_name="search_authorized_knowledge" if gateway_result is not None else None,
        )

    def _gateway_execute(
        self,
        *,
        step: WorkflowStepDefinition,
        intent: Intent,
        tool_name: str,
        arguments: Mapping[str, object],
    ) -> ToolResult | StepArtifact | None:
        """经同一 Tool Gateway 执行并强制按实际 Step Agent 授权。

        None 仅代表旧测试夹具没有传入 Registry；应用构建会始终注入 Registry。
        每一个工具调用都由执行该步骤的 Agent 的最小权限策略授权，而不是由
        workflow 或模型声明任意工具名。
        """
        if self._tool_registry is None:
            return None
        try:
            policy = self._policy_resolver.resolve_for_agent(
                step.agent_key,
                intent=intent,
                required_tools=(tool_name,),
            )
        except AgentExecutionPolicyError as error:
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "failed",
                0,
                reason_code=str(error),
                tool_name=tool_name,
            )
        result = self._tool_registry.execute(tool_name, arguments, context=policy.tool_context())
        if result.success:
            return result
        return StepArtifact(
            step.step_key,
            step.agent_key,
            "failed",
            0,
            reason_code=result.error_code or "TOOL_EXECUTION_UNAVAILABLE",
            tool_name=tool_name,
        )

    def _evidence_guard_step(
        self,
        step: WorkflowStepDefinition,
        completed: dict[str, StepArtifact],
        intent: Intent,
    ) -> StepArtifact:
        """执行证据完整性、来源与版本检查；不通过则阻断后续 Composer。"""
        verdict = self._evidence_guard.evaluate(
            intent=intent,
            artifacts=completed.values(),
            runtime_rules=self._runtime_rules_for_agent("evidence-guard", intent),
        )
        if verdict.passed:
            return StepArtifact(step.step_key, step.agent_key, "ok", 0, bundle_ok=True)
        return StepArtifact(
            step.step_key,
            step.agent_key,
            "failed",
            0,
            reason_code=verdict.reason_code,
            bundle_ok=False,
        )

    def _composer_step(
        self,
        step: WorkflowStepDefinition,
        resolved: str,
        completed: dict[str, StepArtifact],
    ) -> StepArtifact:
        """仅由通过 Evidence Guard 的双证据组织本地答案。"""
        if not runtime_rules_enforceable(
            "explanation-composer",
            self._runtime_rules_for_agent("explanation-composer", Intent.MIXED_ANALYSIS),
        ):
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "failed",
                0,
                reason_code="COMPOSER_SKILL_RULES_INVALID",
            )
        guard_passed = any(item.bundle_ok is True for item in completed.values())
        metric = next(
            (item.metric_result for item in completed.values() if item.metric_result is not None),
            None,
        )
        rag = next(
            (item.rag_result for item in completed.values() if item.rag_result is not None), None
        )
        if not guard_passed or metric is None or rag is None:
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "failed",
                0,
                reason_code="COMPOSER_UNGUARDED_EVIDENCE",
            )
        try:
            answer = self._composer.compose(resolved, metric, rag)
        except Exception:
            # 本地模板仍可使用已验证证据；不让可选组织器异常丢失事实。
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "skipped",
                0,
                reason_code="COMPOSER_EXECUTION_UNAVAILABLE",
            )
        if not isinstance(answer, str) or not answer.strip() or len(answer) > 10_000:
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "failed",
                0,
                reason_code="COMPOSER_OUTPUT_INVALID",
            )
        return StepArtifact(
            step.step_key,
            step.agent_key,
            "ok",
            0,
            composed_answer=answer,
        )

    def _output_guard_precheck_step(
        self,
        step: WorkflowStepDefinition,
        completed: dict[str, StepArtifact],
        intent: Intent,
    ) -> StepArtifact:
        """在组装前检查该路由所需证据，最终文本检查在 _finalize_output_guard 完成。"""
        if not runtime_rules_enforceable(
            "output-guard", self._runtime_rules_for_agent("output-guard", intent)
        ):
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "failed",
                0,
                reason_code="OUTPUT_GUARD_SKILL_RULES_INVALID",
            )
        verdict = self._evidence_guard.evaluate(
            intent=intent,
            artifacts=completed.values(),
            runtime_rules=self._runtime_rules_for_agent("evidence-guard", intent),
        )
        return StepArtifact(
            step.step_key,
            step.agent_key,
            "ok" if verdict.passed else "failed",
            0,
            reason_code=verdict.reason_code,
        )

    def _finalize_output_guard(
        self,
        *,
        result: AssistantResult,
        artifacts: dict[str, StepArtifact],
        decision: RouteDecision,
        session_id: str,
        question: str,
        resolved: str,
    ) -> tuple[AssistantResult, dict[str, StepArtifact]]:
        """对最终答案再执行一次 Guard；拒绝时不让原答案进入 Memory 或成功轨迹。"""
        output_step_key = next(
            (key for key, artifact in artifacts.items() if artifact.agent_key == "output-guard"),
            None,
        )
        if result.degraded_reason is not None:
            return result, artifacts
        if output_step_key is None:
            verdict_reason = "OUTPUT_GUARD_STEP_MISSING"
        else:
            verdict = self._output_guard.evaluate(
                intent=decision.intent,
                result=result,
                artifacts=artifacts.values(),
                runtime_rules=self._runtime_rules_for_agent("output-guard", decision.intent),
            )
            verdict_reason = verdict.reason_code if not verdict.passed else None
        if verdict_reason is None:
            return result, artifacts
        if output_step_key is not None:
            artifacts[output_step_key] = replace(
                artifacts[output_step_key], status="failed", reason_code=verdict_reason
            )
        if decision.intent is Intent.MIXED_ANALYSIS and output_step_key is not None:
            evidence_verdict = self._evidence_guard.evaluate(
                intent=decision.intent,
                artifacts=artifacts.values(),
                runtime_rules=self._runtime_rules_for_agent("evidence-guard", decision.intent),
            )
            metric = next(
                (
                    item.metric_result
                    for item in artifacts.values()
                    if item.metric_result is not None
                ),
                None,
            )
            rag = next(
                (item.rag_result for item in artifacts.values() if item.rag_result is not None),
                None,
            )
            if evidence_verdict.passed and metric is not None and rag is not None:
                return replace(
                    result,
                    answer=render_evidence_only_bundle(_EvidenceView(metric, rag)),
                    sources=rag.sources,
                    metric_evidence=metric.evidence,
                    rag_evidence=rag.evidence,
                    answer_mode="mixed_evidence_only",
                    degraded_reason="OUTPUT_GUARD_REJECTED",
                    prompt_contract_version=None,
                    model_runtime_mode="TEMPLATE_ONLY",
                    model_runtime_ref=None,
                ), artifacts
        boundary = unavailable_boundary("OUTPUT_GUARD_REJECTED")
        return self._boundary_result(boundary, session_id, question, resolved, decision), artifacts

    def _preflight_workflow_skill_policies(
        self,
        workflow: WorkflowDefinition,
        intent: Intent,
    ) -> None:
        """每个工作流角色均须有可编译的 Skill，不能只让 Studio 展示。"""
        for step in workflow.steps:
            self._policy_resolver.resolve_for_agent(step.agent_key, intent=intent)

    def _runtime_rules_for_agent(self, agent_key: str, intent: Intent):
        """运行时再次解析 Skill；文件变更后不会沿用展示缓存或失效规则。"""
        try:
            return self._policy_resolver.resolve_for_agent(agent_key, intent=intent).runtime_rules
        except AgentExecutionPolicyError:
            return ()

    def _assemble_result(
        self,
        *,
        session_id: str,
        question: str,
        resolved: str,
        decision: RouteDecision,
        workflow: WorkflowDefinition,
        artifacts: dict[str, StepArtifact],
    ) -> AssistantResult:
        """按路由语义组装统一结果：成功、本地降级或稳定拒答。"""
        del workflow
        failed_required = next(
            (
                artifact
                for artifact in artifacts.values()
                if artifact.status == "failed"
                and artifact.reason_code not in {None, "STEP_NOT_RUN"}
            ),
            None,
        )
        metric = next(
            (
                artifact.metric_result
                for artifact in artifacts.values()
                if artifact.metric_result is not None
            ),
            None,
        )
        rag = next(
            (
                artifact.rag_result
                for artifact in artifacts.values()
                if artifact.rag_result is not None
            ),
            None,
        )
        snapshot = next(
            (
                artifact.snapshot_result
                for artifact in artifacts.values()
                if artifact.snapshot_result is not None
            ),
            None,
        )

        if failed_required is not None:
            boundary = self._failure_boundary(decision.intent, failed_required.reason_code)
            return self._boundary_result(boundary, session_id, question, resolved, decision)

        # 阶段 14：域指标（财务/CRM）与近 N 天趋势（数据分析）
        if decision.intent in {Intent.FINANCE_METRIC, Intent.CRM_METRIC} and metric is not None:
            is_trend = TREND_RANGE_PATTERN.search(resolved) is not None
            return self._assemble_metric_success(
                answer=render_trend_query_result(metric)
                if is_trend
                else render_metric_query_result(metric),
                session_id=session_id,
                question=question,
                resolved=resolved,
                decision=decision,
                metric=metric,
                answer_mode="controlled_trend" if is_trend else "controlled_metric",
            )
        if decision.intent is Intent.TREND_METRIC and metric is not None:
            return self._assemble_metric_success(
                answer=render_trend_query_result(metric),
                session_id=session_id,
                question=question,
                resolved=resolved,
                decision=decision,
                metric=metric,
                answer_mode="controlled_trend",
            )
        # 阶段 14：域单据快照（报销单/商机/退款单）
        if decision.intent in {Intent.EXPENSE_QUERY, Intent.LEAD_QUERY, Intent.REFUND_QUERY}:
            if snapshot is None:
                boundary = unavailable_boundary("MISSING_COMPLETE_MIXED_EVIDENCE")
                return self._boundary_result(boundary, session_id, question, resolved, decision)
            answer = render_snapshot_result(snapshot)
            return self._assistant_result(
                answer,
                decision,
                session_id,
                resolved,
                answer_mode="controlled_fact",
            )

        if decision.intent is Intent.STRUCTURED_METRIC and metric is not None:
            answer = render_metric_query_result(metric)
            return self._assistant_result(
                answer,
                decision,
                session_id,
                resolved,
                answer_mode="controlled_metric",
                metric_evidence=metric.evidence,
            )

        if decision.intent is Intent.RAG_DOCUMENT and rag is not None:
            answer = rag.text
            return self._assistant_result(
                answer,
                decision,
                session_id,
                resolved,
                sources=rag.sources,
                answer_mode="authorized_rag",
                retrieval_mode=rag.evidence.retrieval_mode,
                rag_evidence=rag.evidence,
            )

        if decision.intent is Intent.MIXED_ANALYSIS and metric is not None and rag is not None:
            fallback = render_evidence_only_bundle(
                _EvidenceView(metric_result=metric, rag_result=rag)
            )
            answer = next(
                (
                    artifact.composed_answer
                    for artifact in artifacts.values()
                    if artifact.composed_answer is not None
                ),
                fallback,
            )
            return self._assistant_result(
                answer,
                decision,
                session_id,
                resolved,
                sources=rag.sources,
                answer_mode="mixed_evidence_only",
                retrieval_mode=rag.evidence.retrieval_mode,
                metric_evidence=metric.evidence,
                rag_evidence=rag.evidence,
            )

        boundary = unavailable_boundary("MISSING_COMPLETE_MIXED_EVIDENCE")
        return self._boundary_result(boundary, session_id, question, resolved, decision)

    def _assemble_metric_success(
        self,
        *,
        answer: str,
        session_id: str,
        question: str,
        resolved: str,
        decision: RouteDecision,
        metric: MetricQueryResult,
        answer_mode: str = "controlled_metric",
    ) -> AssistantResult:
        return self._assistant_result(
            answer,
            decision,
            session_id,
            resolved,
            answer_mode=answer_mode,
            metric_evidence=metric.evidence,
        )

    @staticmethod
    def _failure_boundary(intent: Intent, reason_code: str | None) -> object:
        """按失败类别映射到既有稳定用户边界，保持与 QA Core 相同措辞。"""
        code = reason_code or "MISSING_COMPLETE_MIXED_EVIDENCE"
        unavailable_codes = {
            "MISSING_AUTHORIZED_DOCUMENTS",
            "NO_RELEVANT_AUTHORIZED_EVIDENCE",
            "MISSING_AUTHORIZED_AFTERSALES_RULES",
            "MISSING_COMPLETE_MIXED_EVIDENCE",
            # 阶段 14：域单据快照不可用边界
            "EXPENSE_NOT_FOUND",
            "LEAD_NOT_FOUND",
            "REFUND_NOT_FOUND",
            "SNAPSHOT_ID_NOT_RESOLVABLE",
            "SNAPSHOT_SERVICE_NOT_CONFIGURED",
        }
        if code in unavailable_codes:
            return unavailable_boundary(code)
        if code == "RAG_NOT_CONFIGURED":
            return unavailable_boundary("MISSING_AUTHORIZED_DOCUMENTS")
        if code in {"METRIC_SERVICE_NOT_CONFIGURED"}:
            code = "NO_PUBLISHED_DATA_VERSION"
        structured_codes = {
            "NO_PUBLISHED_DATA_VERSION",
            "MISSING_PUBLISHED_DATA_FOR_DATE",
            "METRIC_NOT_ALLOWLISTED",
            "UNSAFE_QUERY_TEXT",
            "SOURCE_SYSTEM_NOT_ALLOWED",
            "DATE_SCOPE_NOT_SUPPORTED",
        }
        if code in structured_codes:
            if intent is Intent.MIXED_ANALYSIS:
                return mixed_error_boundary(f"STRUCTURED_EVIDENCE_UNAVAILABLE:{code}")
            return structured_error_boundary(code)
        if intent is Intent.MIXED_ANALYSIS:
            return mixed_error_boundary(f"RAG_EVIDENCE_UNAVAILABLE:{code}")
        return rag_error_boundary(code)

    def _boundary_result(
        self,
        boundary,
        session_id: str,
        question: str,
        resolved: str,
        decision: RouteDecision,
    ) -> AssistantResult:
        return self._assistant_result(
            boundary.answer,
            decision,
            session_id,
            resolved,
            answer_mode=boundary.answer_mode,
            degraded_reason=boundary.reason_code,
        )

    @staticmethod
    def _assistant_result(
        answer: str,
        decision: RouteDecision,
        session_id: str,
        resolved: str,
        *,
        sources: list | None = None,
        answer_mode: str,
        retrieval_mode: str = "not_applicable",
        degraded_reason: str | None = None,
        metric_evidence: MetricEvidence | None = None,
        rag_evidence: RagEvidence | None = None,
    ) -> AssistantResult:
        return AssistantResult(
            answer=answer,
            sources=sources or [],
            decision=decision,
            session_id=session_id,
            resolved_question=resolved,
            answer_mode=answer_mode,
            retrieval_mode=retrieval_mode,
            degraded_reason=degraded_reason,
            metric_evidence=metric_evidence,
            rag_evidence=rag_evidence,
        )


@dataclass(frozen=True)
class _EvidenceView:
    """渲染所需的最小双证据视图（兼容 render_evidence_only_bundle 契约）。"""

    metric_result: MetricQueryResult
    rag_result: AuthorizedRagResult
