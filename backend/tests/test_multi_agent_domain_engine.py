# =============================================================================
# QA Core 模块说明：backend/tests/test_multi_agent_domain_engine.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""阶段 14 固定图引擎的域证据路径：财务/CRM 指标、单据快照与趋势回归。"""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from app.domain_snapshots import DomainSnapshotResult
from app.memory import ConversationMemory
from app.multi_agent_control_plane import (
    DefinitionState,
    LocalMultiAgentControlPlane,
    WorkflowDefinition,
    build_default_control_plane,
)
from app.multi_agent_engine import FixedGraphExecutionEngine, MultiAgentRouteNotRegistered
from app.structured_metrics import MetricName, MetricQueryPlan, MetricQueryResult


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
        domain=workflow.domain,
    )


class _DomainMetricStub:
    def __init__(self, metric: MetricName, value: str = "860.00") -> None:
        self.metric = metric
        self.value = value
        self.calls = 0

    def execute_question(self, question: str) -> MetricQueryResult:
        del question
        self.calls += 1
        return MetricQueryResult(
            plan=MetricQueryPlan(
                metric=self.metric,
                business_dates=(date(2026, 1, 15),),
                source_system="public-synthetic-finance",
            ),
            data_version_id="domain-version-id",
            data_version_key="domain-version-key",
            values_by_date=((date(2026, 1, 15), Decimal(self.value)),),
            currency="CNY",
        )


class _TrendMetricStub:
    def execute_question(self, question: str) -> MetricQueryResult:
        del question
        return MetricQueryResult(
            plan=MetricQueryPlan(
                metric=MetricName.SALES_AMOUNT,
                business_dates=(
                    date(2026, 1, 14),
                    date(2026, 1, 15),
                    date(2026, 1, 16),
                ),
                source_system="public-synthetic",
            ),
            data_version_id="trend-version-id",
            data_version_key="trend-version-key",
            values_by_date=(
                (date(2026, 1, 14), Decimal("100.00")),
                (date(2026, 1, 15), Decimal("150.00")),
                (date(2026, 1, 16), Decimal("120.00")),
            ),
        )


class _SnapshotStub:
    def __init__(self, found: dict[str, DomainSnapshotResult] | None = None) -> None:
        self._found = found or {}

    def lookup(self, source_id: str) -> DomainSnapshotResult | None:
        return self._found.get(source_id)


def _expense_result(source_id: str) -> DomainSnapshotResult:
    return DomainSnapshotResult(
        kind_label="报销单",
        data_version_id="version-id",
        data_version_key="version-expense",
        source_system="public-synthetic-finance",
        labeled_values=(
            ("报销单号", source_id),
            ("状态", "已报销"),
            ("报销金额", Decimal("860.00")),
        ),
    )


class DomainFixedGraphEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.memory = ConversationMemory()
        self.plane = build_default_control_plane()
        self.finance_metrics = _DomainMetricStub(MetricName.EXPENSE_AMOUNT)
        self.snapshot_services = {
            "expense": _SnapshotStub({"EXP-10001": _expense_result("EXP-10001")}),
            "lead": _SnapshotStub(),
            "refund": _SnapshotStub(),
        }

    def _engine(self, *keys: str, trend: bool = False) -> FixedGraphExecutionEngine:
        plane = LocalMultiAgentControlPlane(
            agents=self.plane.list_agents(),
            workflows=tuple(_registered(self.plane, key) for key in keys),
        )
        return FixedGraphExecutionEngine(
            control_plane=plane,
            structured_metrics=_TrendMetricStub() if trend else None,
            authorized_rag=None,
            memory=self.memory,
            finance_metrics=self.finance_metrics,
            snapshot_services=self.snapshot_services,  # type: ignore[arg-type]
        )

    def test_finance_metric_workflow_returns_controlled_metric_from_domain_service(self) -> None:
        engine = self._engine("finance-metric")
        outcome = engine.run(session_id="s1", question="2026-01-15 的报销金额")

        self.assertEqual(outcome.result.answer_mode, "controlled_metric")
        self.assertEqual(outcome.trace.workflow_key, "finance-metric")
        self.assertEqual(outcome.result.metric_evidence.metric, "expense_amount")
        self.assertEqual(self.finance_metrics.calls, 1)
        self.assertIn("报销金额", outcome.result.answer)

    def test_expense_snapshot_workflow_returns_controlled_fact(self) -> None:
        engine = self._engine("finance-expense-query")
        outcome = engine.run(session_id="s1", question="报销单 EXP-10001 的审批进度")

        self.assertEqual(outcome.result.answer_mode, "controlled_fact")
        self.assertEqual(outcome.trace.workflow_key, "finance-expense-query")
        self.assertIn("报销单快照", outcome.result.answer)
        self.assertIn("报销单号=EXP-10001", outcome.result.answer)
        steps = {step.step_key: step.status for step in outcome.trace.steps}
        self.assertEqual(steps, {"coordinate": "ok", "fetch-expense": "ok", "verify-output": "ok"})

    def test_snapshot_miss_degrades_to_not_found_boundary(self) -> None:
        engine = self._engine("refund-progress-query")
        outcome = engine.run(session_id="s1", question="退款单 RFD-99999 的进度")

        self.assertEqual(outcome.result.answer_mode, "evidence_unavailable")
        self.assertEqual(outcome.result.degraded_reason, "REFUND_NOT_FOUND")
        steps = {step.step_key: step.status for step in outcome.trace.steps}
        self.assertEqual(steps["fetch-refund"], "failed")

    def test_crm_metric_requires_crm_service_and_rejects_retail_only(self) -> None:
        # 未装配 CRM 指标服务时按既有边界映射为“无已发布数据版本”措辞。
        engine = self._engine("crm-metric")
        outcome = engine.run(session_id="s1", question="2026-01-15 的商机金额")

        self.assertEqual(outcome.result.answer_mode, "evidence_unavailable")
        self.assertEqual(outcome.result.degraded_reason, "NO_PUBLISHED_DATA_VERSION")

    def test_trend_workflow_returns_controlled_trend(self) -> None:
        engine = self._engine("trend-evidence", trend=True)
        outcome = engine.run(session_id="s1", question="截至 2026-01-16 近3天销售额趋势")

        self.assertEqual(outcome.result.answer_mode, "controlled_trend")
        self.assertEqual(outcome.trace.workflow_key, "trend-evidence")
        self.assertIn("近 3 天趋势", outcome.result.answer)
        steps = {step.step_key: step.status for step in outcome.trace.steps}
        self.assertEqual(steps["fetch-trend"], "ok")

    def test_draft_domain_workflow_is_not_executable(self) -> None:
        plane = build_default_control_plane()  # 全部默认工作流为 draft
        engine = FixedGraphExecutionEngine(
            control_plane=plane,
            structured_metrics=None,
            authorized_rag=None,
            memory=self.memory,
            finance_metrics=self.finance_metrics,
        )
        with self.assertRaises(MultiAgentRouteNotRegistered):
            engine.run(session_id="s1", question="2026-01-15 的报销金额")


if __name__ == "__main__":
    unittest.main()
