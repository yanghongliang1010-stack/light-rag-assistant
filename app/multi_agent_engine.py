"""可执行固定图多 Agent 编排：三条只读路线、证据守卫与本地降级。

执行引擎只采用已发布（registered）工作流；请求路由没有已注册工作流时
抛 ``MultiAgentRouteNotRegistered``，由运行时适配层回退既有 QA Core
处理，保证默认聊天行为不变。证据步骤全部走既有受控服务；可选 Composer
未启用时混合路线只返回本地双证据，不组织经营结论。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter
from typing import Mapping, Protocol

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
from app.routing import RouteDecision, route_question
from app.service import (
    AssistantResult,
    _asks_aftersales_rules,
)
from app.structured_metrics import (
    ControlledMetricQueryService,
    MetricEvidence,
    MetricQueryResult,
    StructuredMetricError,
    render_metric_query_result,
    render_trend_query_result,
)

ENGINE_CONTRACT_VERSION = "multi-agent-fixed-graph-v1"
DEFAULT_TOTAL_DEADLINE_SECONDS = 20.0

_AFTERSALES_RULE_REASON = "MISSING_AUTHORIZED_AFTERSALES_RULES"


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


@dataclass(frozen=True)
class ExecutionOutcome:
    """执行结果：统一 AssistantResult 与安全轨迹。"""

    result: AssistantResult
    trace: ExecutionTrace


class ExplanationComposer(Protocol):
    """可选解释组织器；无工具权限，只接收已通过校验的证据。"""

    def compose(
        self, question: str, metric: MetricQueryResult | None, rag: AuthorizedRagResult | None
    ) -> object: ...


class RunRecorder(Protocol):
    """运行轨迹持久化的最小契约；实现方负责白名单与原子写入。"""

    def save(self, outcome: ExecutionOutcome) -> str: ...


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
    ) -> None:
        self._control_plane = control_plane
        self._structured_metrics = structured_metrics
        self._authorized_rag = authorized_rag
        self._memory = memory
        self._composer = composer
        self._run_recorder = run_recorder
        self._finance_metrics = finance_metrics
        self._crm_metrics = crm_metrics
        self._snapshot_services = snapshot_services or {}

    def registered_workflow_for(self, intent: Intent) -> WorkflowDefinition | None:
        """只返回该路由已发布（registered）的工作流；草稿不可执行。"""
        for workflow in self._control_plane.list_workflows():
            if intent in workflow.route_intents:
                if workflow.state is DefinitionState.REGISTERED:
                    return workflow
                return None
        return None

    def run(self, *, session_id: str, question: str) -> ExecutionOutcome:
        """执行一次固定图；未注册路由抛 MultiAgentRouteNotRegistered。"""
        started_at = perf_counter()
        completed_at = datetime.now(UTC)
        resolved = self._memory.resolve(session_id, question)
        decision = route_question(resolved)
        workflow = self.registered_workflow_for(decision.intent)
        if workflow is None:
            raise MultiAgentRouteNotRegistered(decision.intent, decision.reason_code)
        artifacts = self._run_steps(workflow, resolved)
        result = self._assemble_result(
            session_id=session_id,
            question=question,
            resolved=resolved,
            decision=decision,
            workflow=workflow,
            artifacts=artifacts,
        )
        outcome = ExecutionOutcome(
            result=result,
            trace=ExecutionTrace(
                workflow_key=workflow.workflow_key,
                workflow_version=workflow.version,
                route_intent=decision.intent,
                reason_code=result.degraded_reason or decision.reason_code,
                execution_mode="fixed_graph",
                answer_mode=result.answer_mode,
                steps=tuple(artifacts.values()),
                total_elapsed_ms=round((perf_counter() - started_at) * 1000),
                completed_at=completed_at,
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
            self._run_recorder.save(outcome)
        return outcome

    def _run_steps(self, workflow: WorkflowDefinition, resolved: str) -> dict[str, StepArtifact]:
        completed: dict[str, StepArtifact] = {}
        for step in workflow.steps:
            dependencies_ok = all(
                dependency in completed and completed[dependency].status in {"ok", "skipped"}
                for dependency in step.depends_on
            )
            if not dependencies_ok:
                if step.required:
                    completed[step.step_key] = StepArtifact(
                        step.step_key,
                        step.agent_key,
                        "failed",
                        0,
                        reason_code="STEP_NOT_RUN",
                    )
                else:
                    completed[step.step_key] = StepArtifact(
                        step.step_key,
                        step.agent_key,
                        "skipped",
                        0,
                        reason_code="DEPENDENCY_NOT_MET",
                    )
                continue
            artifact = self._run_step_with_timeout(step, resolved, completed)
            completed[step.step_key] = artifact
            if step.required and artifact.status == "failed":
                # 关键步骤失败：终止整图，后续必选步骤标为未运行（可选步骤跳过）。
                for remaining in workflow.steps:
                    if remaining.step_key in completed:
                        continue
                    if remaining.required:
                        completed[remaining.step_key] = StepArtifact(
                            remaining.step_key,
                            remaining.agent_key,
                            "failed",
                            0,
                            reason_code="STEP_NOT_RUN",
                        )
                    else:
                        completed[remaining.step_key] = StepArtifact(
                            remaining.step_key,
                            remaining.agent_key,
                            "skipped",
                            0,
                            reason_code="STEP_NOT_RUN",
                        )
                return completed
        return completed

    def _run_step_with_timeout(
        self,
        step: WorkflowStepDefinition,
        resolved: str,
        completed: dict[str, StepArtifact],
    ) -> StepArtifact:
        started_at = perf_counter()

        def invoke() -> StepArtifact:
            return self._dispatch_step(step, resolved, completed)

        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                artifact = pool.submit(invoke).result(timeout=max(step.timeout_ms / 1000, 0.1))
        except FutureTimeout:
            log_event("agent.step_timeout", component="multi_agent", step_key=step.step_key)
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "failed",
                round((perf_counter() - started_at) * 1000),
                reason_code="STEP_TIMEOUT",
            )
        return artifact

    def _dispatch_step(
        self,
        step: WorkflowStepDefinition,
        resolved: str,
        completed: dict[str, StepArtifact],
    ) -> StepArtifact:
        started_at = perf_counter()
        handler = {
            "coordinator": lambda: StepArtifact(step.step_key, step.agent_key, "ok", 0),
            "metric-evidence": lambda: self._metric_evidence_step(step, resolved),
            "knowledge-evidence": lambda: self._knowledge_evidence_step(step, resolved),
            "evidence-guard": lambda: self._evidence_guard_step(step, completed),
            "explanation-composer": lambda: self._composer_step(step),
            "output-guard": lambda: StepArtifact(step.step_key, step.agent_key, "ok", 0),
            # 阶段 14：多业务域证据步骤
            "finance-metric-evidence": lambda: self._domain_metric_step(
                step, resolved, service=self._finance_metrics
            ),
            "crm-metric-evidence": lambda: self._domain_metric_step(
                step, resolved, service=self._crm_metrics
            ),
            "data-analysis-evidence": lambda: self._metric_evidence_step(step, resolved),
            "finance-evidence": lambda: self._snapshot_evidence_step(
                step, resolved, service_key="expense", pattern=EXPENSE_PATTERN
            ),
            "crm-evidence": lambda: self._snapshot_evidence_step(
                step, resolved, service_key="lead", pattern=LEAD_PATTERN
            ),
            "refund-evidence": lambda: self._snapshot_evidence_step(
                step, resolved, service_key="refund", pattern=REFUND_PATTERN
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
        )

    def _metric_evidence_step(self, step: WorkflowStepDefinition, resolved: str) -> StepArtifact:
        if self._structured_metrics is None:
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "failed",
                0,
                reason_code="METRIC_SERVICE_NOT_CONFIGURED",
            )
        try:
            result = self._structured_metrics.execute_question(resolved)
        except StructuredMetricError as error:
            return StepArtifact(step.step_key, step.agent_key, "failed", 0, reason_code=str(error))
        return StepArtifact(step.step_key, step.agent_key, "ok", 0, metric_result=result)

    def _domain_metric_step(
        self,
        step: WorkflowStepDefinition,
        resolved: str,
        *,
        service: ControlledMetricQueryService | None,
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
        try:
            result = service.execute_question(resolved)
        except StructuredMetricError as error:
            return StepArtifact(step.step_key, step.agent_key, "failed", 0, reason_code=str(error))
        return StepArtifact(step.step_key, step.agent_key, "ok", 0, metric_result=result)

    def _snapshot_evidence_step(
        self,
        step: WorkflowStepDefinition,
        resolved: str,
        *,
        service_key: str,
        pattern,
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
        try:
            result = service.lookup(match.group(0).upper())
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

    def _knowledge_evidence_step(self, step: WorkflowStepDefinition, resolved: str) -> StepArtifact:
        if self._authorized_rag is None:
            return StepArtifact(
                step.step_key,
                step.agent_key,
                "failed",
                0,
                reason_code="MISSING_AUTHORIZED_DOCUMENTS",
            )
        try:
            rag = self._authorized_rag.search(resolved)
        except AuthorizedRagError as error:
            return StepArtifact(step.step_key, step.agent_key, "failed", 0, reason_code=str(error))
        if not rag.sources:
            reason = (
                "MISSING_AUTHORIZED_AFTERSALES_RULES"
                if _asks_aftersales_rules(resolved)
                else "NO_RELEVANT_AUTHORIZED_EVIDENCE"
            )
            return StepArtifact(step.step_key, step.agent_key, "failed", 0, reason_code=reason)
        return StepArtifact(step.step_key, step.agent_key, "ok", 0, rag_result=rag)

    def _evidence_guard_step(
        self, step: WorkflowStepDefinition, completed: dict[str, StepArtifact]
    ) -> StepArtifact:
        """混合图守卫：结构化与授权证据必须齐备；缺一项即终止。"""
        metric_ready = any(
            artifact.status == "ok" and artifact.metric_result is not None
            for artifact in completed.values()
        )
        rag_ready = any(
            artifact.status == "ok" and artifact.rag_result is not None
            for artifact in completed.values()
        )
        if metric_ready and rag_ready:
            return StepArtifact(step.step_key, step.agent_key, "ok", 0, bundle_ok=True)
        return StepArtifact(
            step.step_key,
            step.agent_key,
            "failed",
            0,
            reason_code="MISSING_COMPLETE_MIXED_EVIDENCE",
            bundle_ok=False,
        )

    def _composer_step(self, step: WorkflowStepDefinition) -> StepArtifact:
        if self._composer is None:
            return StepArtifact(
                step.step_key, step.agent_key, "skipped", 0, reason_code="COMPOSER_DISABLED"
            )
        return StepArtifact(
            step.step_key, step.agent_key, "skipped", 0, reason_code="COMPOSER_POLICY_LOCAL"
        )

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
            result = self._boundary_result(boundary, session_id, question, resolved, decision)
            ai_runtime_metrics.record_query_completed(degraded=True)
            return result

        # 阶段 14：域指标（财务/CRM）与近 N 天趋势（数据分析）
        if decision.intent in {Intent.FINANCE_METRIC, Intent.CRM_METRIC} and metric is not None:
            return self._assemble_metric_success(
                answer=render_metric_query_result(metric),
                session_id=session_id,
                question=question,
                resolved=resolved,
                decision=decision,
                metric=metric,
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
            self._memory.record(session_id, question, answer)
            ai_runtime_metrics.record_query_completed(degraded=False)
            return self._assistant_result(
                answer,
                decision,
                session_id,
                resolved,
                answer_mode="controlled_fact",
            )

        if decision.intent is Intent.STRUCTURED_METRIC and metric is not None:
            answer = render_metric_query_result(metric)
            self._memory.record(session_id, question, answer)
            ai_runtime_metrics.record_query_completed(degraded=False)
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
            self._memory.record(session_id, question, answer)
            ai_runtime_metrics.record_rag_result(has_sources=True)
            ai_runtime_metrics.record_query_completed(degraded=False)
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
            answer = fallback
            self._memory.record(session_id, question, answer)
            ai_runtime_metrics.record_rag_result(has_sources=True)
            ai_runtime_metrics.record_query_completed(degraded=False)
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
        self._memory.record(session_id, question, answer)
        ai_runtime_metrics.record_query_completed(degraded=False)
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
        self._memory.record(session_id, question, boundary.answer)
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
