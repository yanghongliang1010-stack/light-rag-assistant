# =============================================================================
# QA Core 模块说明：backend/tests/test_release_governance.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""阶段 15 发布治理状态机的公开合成回归。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app import (
    execution_records,  # noqa: F401 - register shared execution FK for isolated metadata tests
)
from app.auth_bootstrap import metadata
from app.release_governance import ReleaseGovernanceError, ReleaseGovernanceStore
from sqlalchemy import create_engine


class ReleaseGovernanceStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.engine = create_engine(f"sqlite:///{Path(self.directory.name) / 'release.sqlite3'}")
        metadata.create_all(self.engine)
        self.store = ReleaseGovernanceStore(self.engine)

    def tearDown(self) -> None:
        self.engine.dispose()
        self.directory.cleanup()

    def _bootstrap(self):
        return self.store.bootstrap_stable_release(
            workflow_key="structured-evidence",
            workflow_version="v1",
            baseline_ref="synthetic-baseline-v1",
            reviewed_contract_ref="reviewed-0123456789abcdef01234567",
            acknowledged_by_username="owner.admin",
        )

    def _candidate_through_approval(self):
        candidate = self.store.create_candidate(
            workflow_key="structured-evidence",
            workflow_version="v2",
            baseline_ref="synthetic-baseline-v1",
            reviewed_contract_ref="reviewed-0123456789abcdef01234567",
        )
        for gate in ("agent_evaluation", "tool_permission", "security", "regression"):
            candidate = self.store.record_gate(
                release_id=candidate.release_id,
                gate=gate,
                passed=True,
                summary={"pass_rate": 1.0, "suite": "public-synthetic"},
                expected_row_version=candidate.row_version,
            )
        candidate = self.store.request_approval(
            release_id=candidate.release_id,
            expected_row_version=candidate.row_version,
        )
        return self.store.approve(
            release_id=candidate.release_id,
            username="owner.admin",
            expected_row_version=candidate.row_version,
        )

    def test_candidate_must_pass_four_automated_gates_then_explicit_approval(self) -> None:
        self._bootstrap()
        candidate = self._candidate_through_approval()

        self.assertEqual(candidate.state, "approved")
        self.assertEqual(candidate.approved_by_username, "owner.admin")
        self.assertEqual(
            [event.event_type for event in self.store.list_events(release_id=candidate.release_id)],
            [
                "candidate_created",
                "agent_evaluated",
                "tool_permission_checked",
                "security_checked",
                "regression_checked",
                "approval_requested",
                "approved",
            ],
        )

    def test_bootstrap_rejects_existing_baseline_with_multiple_release_records(self) -> None:
        stable = self._bootstrap()
        candidate = self._candidate_through_approval()

        with self.assertRaisesRegex(
            ReleaseGovernanceError, "RELEASE_BOOTSTRAP_ALREADY_INITIALIZED"
        ):
            self._bootstrap()

        releases = self.store.list_candidates(workflow_key="structured-evidence")
        self.assertEqual(len(releases), 2)
        self.assertEqual(self.store.get_candidate(stable.release_id).state, "active")
        self.assertEqual(self.store.get_candidate(candidate.release_id).state, "approved")

    def test_gate_cannot_be_skipped_and_sensitive_summary_is_rejected(self) -> None:
        candidate = self.store.create_candidate(
            workflow_key="structured-evidence",
            workflow_version="v2",
            baseline_ref="synthetic-baseline-v1",
            reviewed_contract_ref="reviewed-0123456789abcdef01234567",
        )
        with self.assertRaisesRegex(ReleaseGovernanceError, "RELEASE_GATE_STATE_INVALID"):
            self.store.record_gate(
                release_id=candidate.release_id,
                gate="security",
                passed=True,
                summary={},
                expected_row_version=candidate.row_version,
            )
        with self.assertRaisesRegex(ReleaseGovernanceError, "RELEASE_SUMMARY_INVALID"):
            self.store.record_gate(
                release_id=candidate.release_id,
                gate="agent_evaluation",
                passed=True,
                summary={"answer": "a user answer must never become release metadata"},
                expected_row_version=candidate.row_version,
            )

    def test_canary_requires_stable_baseline_and_strict_10_25_50_100_sequence(self) -> None:
        candidate = self.store.create_candidate(
            workflow_key="inventory-evidence",
            workflow_version="v2",
            baseline_ref="synthetic-baseline-v1",
            reviewed_contract_ref="reviewed-0123456789abcdef01234567",
        )
        for gate in ("agent_evaluation", "tool_permission", "security", "regression"):
            candidate = self.store.record_gate(
                release_id=candidate.release_id,
                gate=gate,
                passed=True,
                summary={},
                expected_row_version=candidate.row_version,
            )
        candidate = self.store.request_approval(
            release_id=candidate.release_id,
            expected_row_version=candidate.row_version,
        )
        candidate = self.store.approve(
            release_id=candidate.release_id,
            username="owner.admin",
            expected_row_version=candidate.row_version,
        )
        with self.assertRaisesRegex(ReleaseGovernanceError, "RELEASE_STABLE_BASELINE_MISSING"):
            self.store.set_rollout(
                release_id=candidate.release_id,
                percent=10,
                expected_row_version=candidate.row_version,
            )

        self._bootstrap()
        candidate = self._candidate_through_approval()
        with self.assertRaisesRegex(ReleaseGovernanceError, "RELEASE_ROLLOUT_SEQUENCE_INVALID"):
            self.store.set_rollout(
                release_id=candidate.release_id,
                percent=25,
                expected_row_version=candidate.row_version,
            )
        for percent in (10, 25, 50, 100):
            candidate = self.store.set_rollout(
                release_id=candidate.release_id,
                percent=percent,
                expected_row_version=candidate.row_version,
            )
        self.assertEqual(candidate.state, "canary")
        self.assertEqual(candidate.rollout_percent, 100)

    def test_three_unhealthy_events_roll_back_to_explicit_stable_release(self) -> None:
        stable = self._bootstrap()
        candidate = self._candidate_through_approval()
        for percent in (10, 25, 50, 100):
            candidate = self.store.set_rollout(
                release_id=candidate.release_id,
                percent=percent,
                expected_row_version=candidate.row_version,
            )
        candidate = self.store.record_health(
            release_id=candidate.release_id, healthy=False, reason_code="TOOL_POLICY_DENIED"
        )
        self.assertEqual(candidate.health_failure_count, 1)
        candidate = self.store.record_health(
            release_id=candidate.release_id, healthy=False, reason_code="TOOL_POLICY_DENIED"
        )
        self.assertEqual(candidate.health_failure_count, 2)
        candidate = self.store.record_health(
            release_id=candidate.release_id, healthy=False, reason_code="TOOL_POLICY_DENIED"
        )

        self.assertEqual(candidate.state, "rolled_back")
        self.assertEqual(candidate.rollback_reason, "TOOL_POLICY_DENIED")
        self.assertEqual(self.store.get_candidate(stable.release_id).state, "active")

    def test_release_selection_is_session_stable_and_optimistic_conflict_is_rejected(self) -> None:
        self._bootstrap()
        candidate = self._candidate_through_approval()
        candidate = self.store.set_rollout(
            release_id=candidate.release_id,
            percent=10,
            expected_row_version=candidate.row_version,
        )
        selected = self.store.select_for_session(
            workflow_key="structured-evidence", session_id="synthetic-session-1"
        )
        self.assertIsNotNone(selected)
        self.assertEqual(
            selected.release_id,
            self.store.select_for_session(
                workflow_key="structured-evidence", session_id="synthetic-session-1"
            ).release_id,
        )
        with self.assertRaisesRegex(ReleaseGovernanceError, "RELEASE_OPTIMISTIC_CONFLICT"):
            self.store.set_rollout(
                release_id=candidate.release_id,
                percent=25,
                expected_row_version=candidate.row_version - 1,
            )


if __name__ == "__main__":
    unittest.main()
