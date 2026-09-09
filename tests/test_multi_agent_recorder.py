"""多 Agent 运行轨迹记录的公开合成回归。"""

from __future__ import annotations

import tempfile
import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine

from app import import_models  # noqa: F401
from app.auth_bootstrap import metadata
from app.import_models import agent_run, agent_run_step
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
    build_default_control_plane,
)
from app.multi_agent_engine import FixedGraphExecutionEngine
from app.multi_agent_recorder import SqlMultiAgentRunRecorder
from app.structured_metrics import (
    MetricName,
    MetricQueryPlan,
    MetricQueryResult,
)


class _MetricsStub:
    def __init__(self, result: MetricQueryResult) -> None:
        self.result = result

    def execute_question(self, question: str) -> MetricQueryResult:
        return self.result


def _registered(plane: LocalMultiAgentControlPlane, key: str) -> WorkflowDefinition:
    workflow = next(w for w in plane.list_workflows() if w.workflow_key == key)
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


class MultiAgentRunRecorderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.engine = create_engine(f"sqlite:///{Path(self.directory.name) / 'runs.sqlite3'}")
        metadata.create_all(self.engine)
        self.recorder = SqlMultiAgentRunRecorder(self.engine)
        publisher = KnowledgeBasePublisher(self.engine)
        publisher.publish(
            version_key="kb-recorder-v1",
            documents=(
                KnowledgeDocumentInput(
                    source_name="policy.txt",
                    document_kind="POLICY",
                    text="公开合成售后政策：签收后七天内可以无理由退货。",
                    authorization_scope_ref="public-synthetic-v1",
                ),
            ),
            now=datetime(2026, 9, 9, tzinfo=UTC),
        )
        self.memory = ConversationMemory()
        self.metric_result = MetricQueryResult(
            plan=MetricQueryPlan(
                metric=MetricName.SALES_AMOUNT,
                business_dates=(date(2026, 1, 14),),
                source_system="public-synthetic",
            ),
            data_version_id="data-id",
            data_version_key="data-v1",
            values_by_date=((date(2026, 1, 14), Decimal("190.00")),),
        )

    def tearDown(self) -> None:
        self.engine.dispose()
        self.directory.cleanup()

    def _engine(self, *, rag: DatabaseAuthorizedRagService) -> FixedGraphExecutionEngine:
        plane = build_default_control_plane()
        plane = LocalMultiAgentControlPlane(
            agents=plane.list_agents(),
            workflows=tuple(
                _registered(plane, key)
                for key in ("structured-evidence", "mixed-evidence", "knowledge-evidence")
            ),
        )
        return FixedGraphExecutionEngine(
            control_plane=plane,
            structured_metrics=_MetricsStub(self.metric_result),
            authorized_rag=rag,
            memory=self.memory,
            run_recorder=self.recorder,
        )

    def test_successful_structured_run_is_recorded_without_business_text(self) -> None:
        self._engine(rag=DatabaseAuthorizedRagService(self.engine)).run(
            session_id="s1", question="比较 2026-01-14 与 2026-01-15 的销售额"
        )

        runs = self.recorder.list_runs()
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0].workflow_key, "structured-evidence")
        self.assertEqual(runs[0].run_state, "completed")
        self.assertEqual(runs[0].answer_mode, "controlled_metric")
        self.assertFalse(runs[0].model_called)

        detail = self.recorder.load_run(runs[0].run_id)
        self.assertIsNotNone(detail)
        self.assertEqual(len(detail.steps), 3)
        self.assertEqual(detail.steps[1]["step_key"], "fetch-metric")
        self.assertEqual(detail.steps[1]["agent_key"], "metric-evidence")
        self.assertEqual(detail.steps[1]["step_state"], "ok")
        # 记录绝不包含问题、答案、证据正文或业务数值。
        with self.engine.connect() as connection:
            raw = connection.execute(agent_run.select()).mappings().one()
            step_row = connection.execute(agent_run_step.select()).mappings().first()
        body_text = " ".join(str(value) for value in raw.values())
        step_text = " ".join(str(value) for value in step_row.values())
        for forbidden in ("销售额", "190", "比较 2026", "结构化事实"):
            self.assertNotIn(forbidden, body_text)
            self.assertNotIn(forbidden, step_text)

    def test_failed_rag_run_is_recorded_as_failed_with_steps(self) -> None:
        rag = DatabaseAuthorizedRagService(self.engine)
        engine = self._engine(rag=rag)
        outcome = engine.run(session_id="s1", question="分析 2026-01-14 的销售额并参考发货规则")
        self.assertEqual(outcome.result.degraded_reason, "NO_RELEVANT_AUTHORIZED_EVIDENCE")

        runs = self.recorder.list_runs()
        self.assertEqual(runs[0].run_state, "failed")
        self.assertEqual(runs[0].answer_mode, "evidence_unavailable")
        self.assertEqual(runs[0].reason_code, "NO_RELEVANT_AUTHORIZED_EVIDENCE")
        detail = self.recorder.load_run(runs[0].run_id)
        states = {step["step_key"]: step["step_state"] for step in detail.steps}
        self.assertEqual(states["fetch-knowledge"], "failed")


if __name__ == "__main__":
    unittest.main()
