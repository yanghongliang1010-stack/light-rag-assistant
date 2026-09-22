# =============================================================================
# QA Core 模块说明：backend/tests/test_multi_agent_engine.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""固定图执行引擎的公开合成回归。"""

from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from app import import_models  # noqa: F401
from app.auth_bootstrap import metadata
from app.knowledge_store import (
    DatabaseAuthorizedRagService,
    KnowledgeBasePublisher,
    KnowledgeDocumentInput,
)
from app.memory import ConversationMemory
from app.multi_agent_control_plane import (
    DefinitionState,
    LocalMultiAgentControlPlane,
    WorkflowDefinition,
    WorkflowStepDefinition,
    build_default_control_plane,
)
from app.multi_agent_engine import (
    FixedGraphExecutionEngine,
    MultiAgentRouteNotRegistered,
)
from app.structured_metrics import (
    MetricName,
    MetricQueryPlan,
    MetricQueryResult,
)
from sqlalchemy import create_engine

PUBLISHED_KB_KEY = "kb-mixed-policy-v1"


def _registered(plane: LocalMultiAgentControlPlane, workflow_key: str) -> WorkflowDefinition:
    workflow = next(
        workflow for workflow in plane.list_workflows() if workflow.workflow_key == workflow_key
    )
    return WorkflowDefinition(
        workflow_key=workflow.workflow_key,
        display_name=workflow.display_name,
        description=workflow.description,
        version=workflow.version,
        state=DefinitionState.REGISTERED,
        route_intents=workflow.route_intents,
        steps=workflow.steps,
        execution_mode=workflow.execution_mode,
    )


class _MetricsStub:
    def __init__(self, result: MetricQueryResult | None) -> None:
        self.result = result

    def execute_question(self, question: str) -> MetricQueryResult:
        if self.result is None:
            raise RuntimeError("METRIC_SERVICE_NOT_CONFIGURED")
        return self.result


class FixedGraphExecutionEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.engine = create_engine(f"sqlite:///{Path(self.directory.name) / 'engine.sqlite3'}")
        metadata.create_all(self.engine)
        publisher = KnowledgeBasePublisher(self.engine)
        publisher.publish(
            version_key=PUBLISHED_KB_KEY,
            documents=(
                KnowledgeDocumentInput(
                    source_name="after-sales-policy-synthetic-v1",
                    document_kind="POLICY",
                    text="公开合成售后政策：签收后七天内可以无理由退货。",
                    authorization_scope_ref="public-synthetic-v1",
                ),
            ),
            now=datetime(2026, 9, 9, tzinfo=UTC),
        )
        self.rag = DatabaseAuthorizedRagService(self.engine)
        self.memory = ConversationMemory()
        self.metric_result = MetricQueryResult(
            plan=MetricQueryPlan(
                metric=MetricName.SALES_AMOUNT,
                business_dates=(date(2026, 1, 14), date(2026, 1, 15)),
                source_system="public-synthetic",
            ),
            data_version_id="data-id",
            data_version_key="data-public-synthetic-v1",
            values_by_date=(
                (date(2026, 1, 14), Decimal("190.00")),
                (date(2026, 1, 15), Decimal("135.00")),
            ),
        )

    def tearDown(self) -> None:
        self.engine.dispose()
        self.directory.cleanup()

    def _engine(
        self,
        *,
        metric: MetricQueryResult | None = None,
        registered: bool = False,
    ) -> FixedGraphExecutionEngine:
        plane = build_default_control_plane()
        if registered:
            workflows = tuple(
                _registered(plane, key)
                for key in ("structured-evidence", "knowledge-evidence", "mixed-evidence")
            )
            plane = LocalMultiAgentControlPlane(
                agents=plane.list_agents(),
                workflows=workflows,
            )
        return FixedGraphExecutionEngine(
            control_plane=plane,
            structured_metrics=_MetricsStub(metric),
            authorized_rag=self.rag,
            memory=self.memory,
        )

    def test_draft_workflows_are_not_executable(self) -> None:
        engine = self._engine(metric=self.metric_result)
        with self.assertRaises(MultiAgentRouteNotRegistered):
            engine.run(session_id="s1", question="比较 2026-01-14 与 2026-01-15 的销售额")

    def test_structured_graph_returns_controlled_metric_without_rag_or_model(self) -> None:
        engine = self._engine(metric=self.metric_result, registered=True)
        outcome = engine.run(session_id="s1", question="比较 2026-01-14 与 2026-01-15 的销售额")

        self.assertEqual(outcome.result.answer_mode, "controlled_metric")
        self.assertIsNone(outcome.result.degraded_reason)
        self.assertEqual(
            outcome.result.metric_evidence.data_version_key, "data-public-synthetic-v1"
        )
        self.assertEqual(outcome.result.sources, [])
        steps = {step.step_key: step.status for step in outcome.trace.steps}
        self.assertEqual(
            steps,
            {"coordinate": "ok", "fetch-metric": "ok", "verify-output": "ok"},
        )
        self.assertEqual(outcome.trace.workflow_key, "structured-evidence")

    def test_agent_lifecycle_selector_uses_candidate_policy_and_records_release_ref(self) -> None:
        plane = build_default_control_plane()
        registered = _registered(plane, "structured-evidence")
        base = LocalMultiAgentControlPlane(agents=plane.list_agents(), workflows=(registered,))
        candidate_agents = tuple(
            replace(agent, version="v2") if agent.agent_key == "metric-evidence" else agent
            for agent in base.list_agents()
        )
        candidate_plane = LocalMultiAgentControlPlane(
            agents=candidate_agents, workflows=base.list_workflows()
        )

        class _CandidateSelector:
            def control_plane_for_session(self, *, fallback, session_id):
                self.assertIs(fallback, base)
                self.assertEqual(session_id, "candidate-session")
                return candidate_plane, "00000000-0000-4000-8000-000000000321"

            def assertIs(self, left, right):
                assert left is right

            def assertEqual(self, left, right):
                assert left == right

        engine = FixedGraphExecutionEngine(
            control_plane=base,
            structured_metrics=_MetricsStub(self.metric_result),
            authorized_rag=self.rag,
            memory=self.memory,
            agent_release_selector=_CandidateSelector(),
        )
        outcome = engine.run(
            session_id="candidate-session", question="比较 2026-01-14 与 2026-01-15 的销售额"
        )
        self.assertEqual(outcome.trace.release_ref, "00000000-0000-4000-8000-000000000321")
        self.assertEqual(outcome.result.execution_policy_ref, outcome.trace.policy_ref)

    def test_knowledge_graph_returns_authorized_source_with_version(self) -> None:
        engine = self._engine(metric=self.metric_result, registered=True)
        outcome = engine.run(session_id="s1", question="售后政策是什么？")

        self.assertEqual(outcome.result.answer_mode, "authorized_rag")
        self.assertIn("七天", outcome.result.answer)
        self.assertEqual(outcome.result.rag_evidence.knowledge_base_version_key, PUBLISHED_KB_KEY)
        self.assertEqual(len(outcome.result.sources), 1)

    def test_mixed_graph_uses_guarded_local_composer_without_model(self) -> None:
        engine = self._engine(metric=self.metric_result, registered=True)
        outcome = engine.run(session_id="s1", question="分析 2026-01-14 的销售额并参考售后政策")

        self.assertEqual(outcome.result.answer_mode, "mixed_evidence_only")
        self.assertIn("结构化事实", outcome.result.answer)
        self.assertIn("授权文档证据", outcome.result.answer)
        self.assertIn("未生成经营结论", outcome.result.answer)
        steps = {step.step_key: step.status for step in outcome.trace.steps}
        self.assertEqual(steps["verify-evidence"], "ok")
        self.assertEqual(steps["compose-explanation"], "ok")
        self.assertEqual(outcome.trace.workflow_key, "mixed-evidence")

    def test_mixed_graph_degrades_when_rag_has_no_source(self) -> None:
        plane = build_default_control_plane()
        registered_mixed = _registered(plane, "mixed-evidence")
        plane = LocalMultiAgentControlPlane(
            agents=plane.list_agents(),
            workflows=(registered_mixed,),
        )
        engine = FixedGraphExecutionEngine(
            control_plane=plane,
            structured_metrics=_MetricsStub(self.metric_result),
            authorized_rag=self.rag,
            memory=self.memory,
        )
        # 知识库只含售后政策文档，问发货规则不会命中任何已授权来源。
        outcome = engine.run(session_id="s1", question="分析 2026-01-14 的销售额并参考发货规则")

        self.assertEqual(outcome.result.answer_mode, "evidence_unavailable")
        self.assertEqual(outcome.result.degraded_reason, "NO_RELEVANT_AUTHORIZED_EVIDENCE")
        self.assertIn("无法回答", outcome.result.answer)
        steps = {step.step_key: step.status for step in outcome.trace.steps}
        self.assertEqual(steps["fetch-knowledge"], "failed")
        self.assertEqual(steps["verify-evidence"], "failed")

    def test_step_timeout_fails_the_workflow_without_retry(self) -> None:
        plane = build_default_control_plane()
        slow_workflow = _registered(plane, "structured-evidence")
        slow_workflow = WorkflowDefinition(
            workflow_key=slow_workflow.workflow_key,
            display_name=slow_workflow.display_name,
            description=slow_workflow.description,
            version=slow_workflow.version,
            state=slow_workflow.state,
            route_intents=slow_workflow.route_intents,
            steps=(
                WorkflowStepDefinition(
                    step_key="coordinate",
                    agent_key="coordinator",
                    timeout_ms=100,
                ),
                WorkflowStepDefinition(
                    step_key="fetch-metric",
                    agent_key="metric-evidence",
                    depends_on=("coordinate",),
                    timeout_ms=100,
                ),
                WorkflowStepDefinition(
                    step_key="verify-output",
                    agent_key="output-guard",
                    depends_on=("fetch-metric",),
                    timeout_ms=100,
                ),
            ),
        )
        plane = LocalMultiAgentControlPlane(agents=plane.list_agents(), workflows=(slow_workflow,))

        class _SlowMetrics:
            def execute_question(self, question: str) -> MetricQueryResult:
                import time

                time.sleep(0.5)
                return self.__class__._result

            _result = self.metric_result

        engine = FixedGraphExecutionEngine(
            control_plane=plane,
            structured_metrics=_SlowMetrics(),
            authorized_rag=None,
            memory=self.memory,
        )
        outcome = engine.run(session_id="s1", question="比较 2026-01-14 与 2026-01-15 的销售额")

        self.assertEqual(outcome.result.answer_mode, "evidence_unavailable")
        self.assertIsNotNone(outcome.result.degraded_reason)
        failed = next(step for step in outcome.trace.steps if step.status == "failed")
        self.assertEqual(failed.reason_code, "STEP_TIMEOUT")


if __name__ == "__main__":
    unittest.main()
