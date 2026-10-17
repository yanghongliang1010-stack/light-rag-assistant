# =============================================================================
# QA Core 模块说明：backend/tests/test_fixed_graph_dag.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""P1 固定图真实 DAG、总预算与 Guard 的公开合成回归。"""

from __future__ import annotations

import time
import unittest
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from threading import Barrier, Event, Lock, Thread
from types import SimpleNamespace
from unittest.mock import patch

from app.agent_guards import EvidenceGuard
from app.authorized_rag import AuthorizedRagResult, RagEvidence
from app.memory import ConversationMemory
from app.multi_agent_control_plane import (
    DefinitionState,
    Intent,
    LocalMultiAgentControlPlane,
    WorkflowDefinition,
    build_default_control_plane,
)
from app.multi_agent_engine import FixedGraphExecutionEngine, StepArtifact
from app.retrieval import SearchResult
from app.structured_metrics import MetricName, MetricQueryPlan, MetricQueryResult


def _registered_workflow(key: str) -> WorkflowDefinition:
    plane = build_default_control_plane()
    source = next(item for item in plane.list_workflows() if item.workflow_key == key)
    return WorkflowDefinition(
        workflow_key=source.workflow_key,
        display_name=source.display_name,
        description=source.description,
        version=source.version,
        state=DefinitionState.REGISTERED,
        route_intents=source.route_intents,
        steps=source.steps,
        execution_mode=source.execution_mode,
        domain=source.domain,
    )


def _metric_result(*, version_key: str = "public-metric-v1") -> MetricQueryResult:
    return MetricQueryResult(
        plan=MetricQueryPlan(
            metric=MetricName.SALES_AMOUNT,
            business_dates=(date(2026, 1, 14),),
            source_system="public-synthetic",
        ),
        data_version_id="public-metric-id",
        data_version_key=version_key,
        values_by_date=((date(2026, 1, 14), Decimal("190.00")),),
    )


def _rag_result() -> AuthorizedRagResult:
    evidence = RagEvidence(
        knowledge_base_version_id="public-kb-id",
        knowledge_base_version_key="public-kb-v1",
        retrieval_contract_version="authorized-local-tfidf-v1",
        retrieval_mode="authorized_local_tfidf",
    )
    source = SearchResult(
        text="公开合成政策摘录。",
        score=1.0,
        position=1,
        source="public-policy-v1",
        document_version_id="public-doc-v1",
    )
    return AuthorizedRagResult(text="公开合成政策摘录。", sources=[source], evidence=evidence)


@dataclass
class _ConcurrencyProbe:
    active: int = 0
    maximum: int = 0
    call_count: int = 0
    rendezvous: Barrier | None = None

    def __post_init__(self) -> None:
        self._lock = Lock()

    def call(self, *, delay_seconds: float) -> None:
        with self._lock:
            self.active += 1
            self.maximum = max(self.maximum, self.active)
            self.call_count += 1
        try:
            if self.rendezvous is not None:
                self.rendezvous.wait(timeout=2)
            time.sleep(delay_seconds)
        finally:
            with self._lock:
                self.active -= 1


class _SlowMetrics:
    def __init__(
        self, probe: _ConcurrencyProbe, result: MetricQueryResult, delay_seconds: float
    ) -> None:
        self.probe = probe
        self.result = result
        self.delay_seconds = delay_seconds

    def execute_question(self, question: str) -> MetricQueryResult:
        del question
        self.probe.call(delay_seconds=self.delay_seconds)
        return self.result


class _SlowRag:
    def __init__(self, probe: _ConcurrencyProbe, delay_seconds: float) -> None:
        self.probe = probe
        self.delay_seconds = delay_seconds

    def search(self, question: str):
        del question
        self.probe.call(delay_seconds=self.delay_seconds)
        return _rag_result()


class FixedGraphDagTests(unittest.TestCase):
    def _engine(
        self,
        *,
        workflow_key: str,
        metrics,
        rag,
        total_deadline_seconds: float = 1.0,
        release_selector=None,
    ) -> FixedGraphExecutionEngine:
        base = build_default_control_plane()
        plane = LocalMultiAgentControlPlane(
            agents=base.list_agents(), workflows=(_registered_workflow(workflow_key),)
        )
        return FixedGraphExecutionEngine(
            control_plane=plane,
            structured_metrics=metrics,
            authorized_rag=rag,
            memory=ConversationMemory(),
            total_deadline_seconds=total_deadline_seconds,
            release_selector=release_selector,
        )

    def test_same_dependency_layer_runs_in_parallel_and_fans_in(self) -> None:
        # 两节点必须同时到达屏障；串行实现会失败，不依赖繁忙电脑的绝对耗时。
        probe = _ConcurrencyProbe(rendezvous=Barrier(2))
        engine = self._engine(
            workflow_key="mixed-evidence",
            metrics=_SlowMetrics(probe, _metric_result(), 0.15),
            rag=_SlowRag(probe, 0.15),
            total_deadline_seconds=5.0,
        )

        outcome = engine.run(
            session_id="dag-parallel", question="分析 2026-01-14 的销售额并参考售后政策"
        )

        self.assertEqual(outcome.result.answer_mode, "mixed_evidence_only")
        self.assertGreaterEqual(probe.maximum, 2)
        self.assertEqual(probe.call_count, 2)
        steps = {step.step_key: step.status for step in outcome.trace.steps}
        self.assertEqual(steps["verify-evidence"], "ok")
        self.assertEqual(steps["verify-output"], "ok")

    def test_total_budget_cancels_inflight_and_prevents_downstream_steps(self) -> None:
        probe = _ConcurrencyProbe()
        engine = self._engine(
            workflow_key="mixed-evidence",
            metrics=_SlowMetrics(probe, _metric_result(), 0.35),
            rag=_SlowRag(probe, 0.35),
            total_deadline_seconds=0.08,
        )

        started = time.perf_counter()
        outcome = engine.run(
            session_id="dag-budget", question="分析 2026-01-14 的销售额并参考售后政策"
        )
        elapsed = time.perf_counter() - started

        # 80ms 总预算应在远小于两个 350ms I/O 的时间内返回；CI/本机线程调度
        # 会有少量启动抖动，故留 300ms 上界而不把机器负载误判为预算失效。
        self.assertLess(elapsed, 0.3)
        self.assertEqual(outcome.result.answer_mode, "evidence_unavailable")
        steps = {step.step_key: step.reason_code for step in outcome.trace.steps}
        # 线程调度较慢时节点可能尚未启动，此时正确语义是总预算阻止它启动；
        # 已开始的节点则必须标记为已取消。两者都不能进入 fan-in。
        self.assertIn(
            steps["fetch-metric"], {"STEP_CANCELLED_BY_BUDGET", "WORKFLOW_BUDGET_EXCEEDED"}
        )
        self.assertIn(
            steps["fetch-knowledge"], {"STEP_CANCELLED_BY_BUDGET", "WORKFLOW_BUDGET_EXCEEDED"}
        )
        self.assertEqual(steps["verify-evidence"], "WORKFLOW_BUDGET_EXCEEDED")
        # 已经开始的 I/O 可自行收尾，但预算取消后不能重新发起第二次只读调用。
        time.sleep(0.4)
        self.assertEqual(probe.call_count, 2)

    def test_explicit_cancellation_stops_fan_in_and_prevents_retries(self) -> None:
        probe = _ConcurrencyProbe()
        engine = self._engine(
            workflow_key="mixed-evidence",
            metrics=_SlowMetrics(probe, _metric_result(), 0.35),
            rag=_SlowRag(probe, 0.35),
            total_deadline_seconds=1.0,
        )
        cancellation = Event()
        results = []
        runner = Thread(
            target=lambda: results.append(
                engine.run(
                    session_id="dag-user-cancel",
                    question="分析 2026-01-14 的销售额并参考售后政策",
                    cancellation=cancellation,
                )
            ),
            daemon=True,
        )
        runner.start()
        deadline = time.perf_counter() + 0.25
        while probe.call_count < 2 and time.perf_counter() < deadline:
            time.sleep(0.005)
        cancellation.set()
        runner.join(timeout=0.25)

        self.assertFalse(runner.is_alive(), "用户停止后不应继续等待原始 I/O 收尾")
        self.assertEqual(len(results), 1)
        steps = {step.step_key: step.reason_code for step in results[0].trace.steps}
        self.assertEqual(steps["fetch-metric"], "STEP_CANCELLED_BY_USER")
        self.assertEqual(steps["fetch-knowledge"], "STEP_CANCELLED_BY_USER")
        self.assertEqual(steps["verify-evidence"], "WORKFLOW_CANCELLED_BY_USER")
        time.sleep(0.4)
        self.assertEqual(probe.call_count, 2)

    def test_output_guard_rejects_metric_without_a_version_reference(self) -> None:
        class _Metrics:
            def execute_question(self, question: str) -> MetricQueryResult:
                del question
                return _metric_result(version_key="")

        engine = self._engine(
            workflow_key="structured-evidence",
            metrics=_Metrics(),
            rag=None,
        )
        outcome = engine.run(session_id="guard-invalid", question="2026-01-14 的销售额")

        self.assertEqual(outcome.result.answer_mode, "evidence_unavailable")
        guard_step = next(step for step in outcome.trace.steps if step.step_key == "verify-output")
        self.assertEqual(guard_step.status, "failed")
        self.assertEqual(guard_step.reason_code, "EVIDENCE_GUARD_METRIC_INVALID")

    def test_invalid_compiled_output_skill_blocks_the_workflow(self) -> None:
        engine = self._engine(
            workflow_key="structured-evidence",
            metrics=_SlowMetrics(_ConcurrencyProbe(), _metric_result(), 0),
            rag=None,
        )

        with patch.object(engine, "_runtime_rules_for_agent", return_value=()):
            outcome = engine.run(session_id="skill-invalid", question="2026-01-14 的销售额")

        self.assertEqual(outcome.result.answer_mode, "evidence_unavailable")
        guard_step = next(step for step in outcome.trace.steps if step.step_key == "verify-output")
        self.assertEqual(guard_step.status, "failed")
        self.assertEqual(guard_step.reason_code, "OUTPUT_GUARD_SKILL_RULES_INVALID")

    def test_evidence_guard_rejects_conflicting_metric_versions_before_composition(self) -> None:
        guard = EvidenceGuard()
        verdict = guard.evaluate(
            intent=Intent.STRUCTURED_METRIC,
            artifacts=(
                StepArtifact(
                    "metric-a", "metric-evidence", "ok", 0, metric_result=_metric_result()
                ),
                StepArtifact(
                    "metric-b",
                    "metric-evidence",
                    "ok",
                    0,
                    metric_result=_metric_result(version_key="public-metric-v2"),
                ),
            ),
        )

        self.assertFalse(verdict.passed)
        self.assertEqual(verdict.reason_code, "EVIDENCE_GUARD_METRIC_CONFLICT")

    def test_client_turn_id_is_hashed_and_reused_for_same_execution_retries(self) -> None:
        engine = self._engine(
            workflow_key="structured-evidence",
            metrics=_SlowMetrics(_ConcurrencyProbe(), _metric_result(), 0),
            rag=None,
        )
        client_turn_id = "6e4e9b9f-509b-4dc5-af93-b5a73f5812f8"

        first = engine.run(
            session_id="dag-idempotency",
            question="2026-01-14 的销售额",
            idempotency_key=client_turn_id,
        )
        second = engine.run(
            session_id="dag-idempotency",
            question="2026-01-14 的销售额",
            idempotency_key=client_turn_id,
        )

        self.assertEqual(first.trace.idempotency_ref, second.trace.idempotency_ref)
        self.assertEqual(len(first.trace.idempotency_ref or ""), 24)
        self.assertNotIn(client_turn_id, first.trace.idempotency_ref or "")

    def test_canary_release_reference_is_kept_on_the_safe_trace(self) -> None:
        class _Selector:
            def selection_for(self, *, intent, session_id, fallback):
                del intent, session_id
                return SimpleNamespace(workflow=fallback, release_ref="release-public-v2")

        engine = self._engine(
            workflow_key="structured-evidence",
            metrics=_SlowMetrics(_ConcurrencyProbe(), _metric_result(), 0),
            rag=None,
            release_selector=_Selector(),
        )
        outcome = engine.run(session_id="dag-release", question="2026-01-14 的销售额")

        self.assertEqual(outcome.trace.release_ref, "release-public-v2")


if __name__ == "__main__":
    unittest.main()
