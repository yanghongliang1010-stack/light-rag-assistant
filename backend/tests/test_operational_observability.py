# =============================================================================
# QA Core 模块说明：backend/tests/test_operational_observability.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""P2.5 安全时间序列、告警和人工改进闭环回归。"""

from __future__ import annotations

import unittest
from datetime import UTC, datetime

from app.auth_bootstrap import metadata
from app.operational_observability import (
    ALERT_RULE_ERROR_BUDGET,
    ALERT_RULE_RELEASE_HEALTH,
    OperationalObservabilityError,
    SqlOperationalObservabilityStore,
    record_agent_run_metrics,
)
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool


class OperationalObservabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        metadata.create_all(self.engine)
        self.store = SqlOperationalObservabilityStore(self.engine)

    def tearDown(self) -> None:
        self.engine.dispose()

    def _record_run(self, *, failed: bool) -> None:
        with self.engine.begin() as connection:
            record_agent_run_metrics(
                connection,
                workflow_key="structured-evidence",
                execution_agent_key="metric-evidence",
                run_state="failed" if failed else "completed",
                degraded=failed,
                steps=(
                    {
                        "agent_key": "metric-evidence",
                        "status": "failed" if failed else "ok",
                        "tool_name": "query_metric",
                    },
                ),
                observed_at=datetime.now(UTC),
            )

    def test_persisted_agent_workflow_tool_trends_and_error_budget_dedup_recovery(self) -> None:
        for _ in range(3):
            self._record_run(failed=True)

        workflow_trend = self.store.trend(
            dimension_type="workflow", dimension_key="structured-evidence", hours=24
        )
        tool_trend = self.store.trend(dimension_type="tool", dimension_key="query_metric", hours=24)
        self.assertEqual(
            sum(item.metric_value for item in workflow_trend if item.metric_key == "run_count"), 3
        )
        self.assertEqual(
            sum(item.metric_value for item in workflow_trend if item.metric_key == "failure_count"),
            3,
        )
        self.assertEqual(
            sum(item.metric_value for item in tool_trend if item.metric_key == "tool_call_count"), 3
        )
        self.assertEqual(
            sum(
                item.metric_value for item in tool_trend if item.metric_key == "tool_failure_count"
            ),
            3,
        )

        first = self.store.evaluate_error_budget(hours=24)
        workflow_alert = next(
            item
            for item in first
            if item.dimension_type == "workflow" and item.rule_key == ALERT_RULE_ERROR_BUDGET
        )
        self.assertEqual(workflow_alert.status, "open")
        second = self.store.evaluate_error_budget(hours=24)
        same_alert = next(item for item in second if item.alert_id == workflow_alert.alert_id)
        self.assertGreater(same_alert.occurrence_count, workflow_alert.occurrence_count)

        for _ in range(13):
            self._record_run(failed=False)
        self.store.evaluate_error_budget(hours=24)
        recovered = next(
            item
            for item in self.store.list_alerts(status="recovered")
            if item.alert_id == workflow_alert.alert_id
        )
        self.assertIsNotNone(recovered.recovered_at)

    def test_feedback_and_release_health_need_human_transition_before_baseline(self) -> None:
        candidate = self.store.record_feedback(
            feedback_id="11111111-1111-1111-1111-111111111111",
            feedback_kind="needs_improvement",
            category="routing",
        )
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate.status, "proposed")
        with self.assertRaisesRegex(
            OperationalObservabilityError, "OBSERVABILITY_BASELINE_CONFIRMATION_REQUIRED"
        ):
            self.store.transition_improvement(
                candidate_id=candidate.candidate_id,
                action="include_in_baseline",
                actor_username="owner.admin",
                expected_row_version=candidate.row_version,
                baseline_ref="eval-public-synthetic-v1",
            )

        approved = self.store.transition_improvement(
            candidate_id=candidate.candidate_id,
            action="approve",
            actor_username="owner.admin",
            expected_row_version=candidate.row_version,
        )
        included = self.store.transition_improvement(
            candidate_id=candidate.candidate_id,
            action="include_in_baseline",
            actor_username="owner.admin",
            expected_row_version=approved.row_version,
            baseline_ref="eval-public-synthetic-v1",
        )
        self.assertEqual(included.status, "included_in_baseline")
        self.assertEqual(included.baseline_ref, "eval-public-synthetic-v1")

        release_id = "22222222-2222-2222-2222-222222222222"
        release_candidate = self.store.record_release_health(release_id=release_id, healthy=False)
        repeated = self.store.record_release_health(release_id=release_id, healthy=False)
        self.assertEqual(release_candidate.candidate_id, repeated.candidate_id)
        alert = next(
            item for item in self.store.list_alerts() if item.rule_key == ALERT_RULE_RELEASE_HEALTH
        )
        self.assertEqual(alert.status, "open")
        acknowledged = self.store.acknowledge_alert(
            alert_id=alert.alert_id,
            actor_username="owner.admin",
            expected_row_version=alert.row_version,
        )
        self.assertEqual(acknowledged.status, "acknowledged")
        self.store.record_release_health(release_id=release_id, healthy=True)
        self.assertEqual(self.store.list_alerts(status="recovered")[0].alert_id, alert.alert_id)


if __name__ == "__main__":
    unittest.main()
