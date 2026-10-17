# =============================================================================
# QA Core 模块说明：backend/tests/test_multi_agent_recorder.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""多 Agent 运行轨迹记录的公开合成回归。"""

from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from app import import_models  # noqa: F401
from app.auth_bootstrap import metadata
from app.import_models import agent_run, agent_run_step, operational_metric_point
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
from app.multi_agent_recorder import (
    InMemoryMultiAgentRunRecorder,
    MultiAgentRecordingError,
    SqlMultiAgentRunRecorder,
    recorder_from_environment,
)
from app.structured_metrics import (
    MetricName,
    MetricQueryPlan,
    MetricQueryResult,
)
from sqlalchemy import create_engine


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
    def test_persisted_recorder_environment_requires_postgresql(self) -> None:
        environment = {
            "QA_CORE_TESTING": "true",
            "QA_CORE_ENV": "pilot",
            "QA_CORE_MOCK_SYSTEM_ENABLED": "false",
            "QA_CORE_MULTI_AGENT_RECORDING_ENABLED": "true",
            "QA_CORE_DATABASE_URL": "sqlite:///not-a-pilot.sqlite3",
        }
        with patch.dict("os.environ", environment, clear=True):
            with self.assertRaisesRegex(RuntimeError, "REQUIRES_POSTGRESQL"):
                recorder_from_environment()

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
        self.assertEqual(runs[0].execution_agent_key, "metric-evidence")
        self.assertIsNotNone(runs[0].policy_ref)
        self.assertTrue(runs[0].skill_revisions)
        self.assertEqual(runs[0].token_status, "unknown")
        self.assertEqual(runs[0].cost_status, "unknown")
        self.assertRegex(runs[0].idempotency_ref or "", r"^[a-p]{24}$")

        detail = self.recorder.load_run(runs[0].run_id)
        self.assertIsNotNone(detail)
        self.assertEqual(len(detail.steps), 3)
        self.assertEqual(detail.steps[1]["step_key"], "fetch-metric")
        self.assertEqual(detail.steps[1]["agent_key"], "metric-evidence")
        self.assertEqual(detail.steps[1]["step_state"], "ok")
        self.assertIsNone(detail.steps[1]["tool_name"])
        self.assertEqual(detail.steps[1]["retry_count"], 0)
        self.assertEqual(detail.execution_agent_key, "metric-evidence")
        self.assertRegex(detail.idempotency_ref or "", r"^[a-p]{24}$")
        # 记录绝不包含问题、答案、证据正文或业务数值。
        with self.engine.connect() as connection:
            raw = connection.execute(agent_run.select()).mappings().one()
            step_row = connection.execute(agent_run_step.select()).mappings().first()
            metric_rows = connection.execute(operational_metric_point.select()).mappings().all()
        # 原断言将随机UUID及毫秒计时也作为正文，偶然包含190时会误报。
        # body_text = " ".join(str(value) for value in raw.values())
        # step_text = " ".join(str(value) for value in step_row.values())
        body_text = " ".join(
            str(value)
            for key, value in raw.items()
            if isinstance(value, str) and not key.endswith("_id")
        )
        step_text = " ".join(
            str(value)
            for key, value in step_row.items()
            if isinstance(value, str) and not key.endswith("_id")
        )
        # point_id 是随机 UUID；不能把它当作业务文本参与子串断言，避免偶发
        # 命中业务数字。指标表唯一允许承载文本的字段必须始终不含正文。
        metric_text = " ".join(
            str(row[field])
            for row in metric_rows
            for field in ("dimension_type", "dimension_key", "metric_key", "source_kind")
        )
        for forbidden in ("销售额", "190", "比较 2026", "结构化事实"):
            self.assertNotIn(forbidden, body_text)
            self.assertNotIn(forbidden, step_text)
            self.assertNotIn(forbidden, metric_text)
        self.assertTrue(
            any(
                row["dimension_type"] == "workflow"
                and row["dimension_key"] == "structured-evidence"
                and row["metric_key"] == "run_count"
                for row in metric_rows
            )
        )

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

    def test_recorder_rejects_unregistered_or_tool_mismatched_trace_identity(self) -> None:
        outcome = self._engine(rag=DatabaseAuthorizedRagService(self.engine)).run(
            session_id="s1", question="查询 2026-01-14 的销售额"
        )
        with self.assertRaisesRegex(MultiAgentRecordingError, "EXECUTION_AGENT_INVALID"):
            self.recorder.save(
                replace(
                    outcome,
                    result=replace(outcome.result, execution_agent_key="pi-tool-agent"),
                )
            )
        mismatched_steps = tuple(
            replace(step, tool_name="get_product") if step.agent_key == "metric-evidence" else step
            for step in outcome.trace.steps
        )
        with self.assertRaisesRegex(MultiAgentRecordingError, "STEP_TOOL_OWNER_INVALID"):
            self.recorder.save(
                replace(outcome, trace=replace(outcome.trace, steps=mismatched_steps))
            )

    def test_mock_recorder_keeps_only_safe_ephemeral_step_metadata(self) -> None:
        recorder = InMemoryMultiAgentRunRecorder(maximum_runs=2)
        engine = FixedGraphExecutionEngine(
            control_plane=LocalMultiAgentControlPlane(
                agents=build_default_control_plane().list_agents(),
                workflows=(_registered(build_default_control_plane(), "structured-evidence"),),
            ),
            structured_metrics=_MetricsStub(self.metric_result),
            authorized_rag=DatabaseAuthorizedRagService(self.engine),
            memory=self.memory,
            run_recorder=recorder,
        )
        engine.run(session_id="s1", question="查询 2026-01-14 的销售额")
        run = recorder.list_runs()[0]
        self.assertEqual(run.workflow_key, "structured-evidence")
        self.assertEqual(run.execution_agent_key, "metric-evidence")
        self.assertTrue(run.steps)
        serialized = str(run)
        self.assertNotIn("2026-01-14 的销售额", serialized)
        self.assertNotIn("190.00", serialized)


if __name__ == "__main__":
    unittest.main()
