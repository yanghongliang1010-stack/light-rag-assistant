# =============================================================================
# QA Core 模块说明：backend/tests/test_release_selector.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""会话稳定灰度选择只临时采用已批准候选，不提前注册草稿。"""

from __future__ import annotations

import unittest

from app import (
    execution_records,  # noqa: F401 - register shared execution FK for isolated metadata tests
)
from app.auth_bootstrap import metadata
from app.multi_agent_control_plane import DefinitionState, Intent
from app.multi_agent_store import MultiAgentDefinitionStore
from app.release_governance import ReleaseGovernanceStore
from app.release_selector import ReleaseWorkflowSelector
from sqlalchemy import create_engine


class ReleaseWorkflowSelectorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite://")
        metadata.create_all(self.engine)
        self.definitions = MultiAgentDefinitionStore(self.engine)
        self.definitions.ensure_seeded()
        self.definitions.publish_workflow(workflow_key="structured-evidence")
        self.definitions.create_metadata_draft(
            workflow_key="structured-evidence",
            source_version="v1",
            version="v2",
            display_name="结构化证据流 v2",
            description="公开合成灰度选择回归草稿。",
        )
        self.releases = ReleaseGovernanceStore(self.engine)
        self.releases.bootstrap_stable_release(
            workflow_key="structured-evidence",
            workflow_version="v1",
            workflow_row_version=2,
            baseline_ref="synthetic-baseline-v1",
            reviewed_contract_ref="reviewed-0123456789abcdef01234567",
            acknowledged_by_username="owner.admin",
        )
        candidate = self.releases.create_candidate(
            workflow_key="structured-evidence",
            workflow_version="v2",
            workflow_row_version=1,
            baseline_ref="synthetic-baseline-v1",
            reviewed_contract_ref="reviewed-0123456789abcdef01234567",
        )
        for gate in ("agent_evaluation", "tool_permission", "security", "regression"):
            candidate = self.releases.record_gate(
                release_id=candidate.release_id,
                gate=gate,
                passed=True,
                summary={},
                expected_row_version=candidate.row_version,
            )
        candidate = self.releases.request_approval(
            release_id=candidate.release_id,
            expected_row_version=candidate.row_version,
        )
        candidate = self.releases.approve(
            release_id=candidate.release_id,
            username="owner.admin",
            expected_row_version=candidate.row_version,
        )
        self.candidate = self.releases.set_rollout(
            release_id=candidate.release_id,
            percent=10,
            expected_row_version=candidate.row_version,
        )
        self.selector = ReleaseWorkflowSelector(
            release_store=self.releases,
            definition_store=self.definitions,
            reviewed_contract_ref_provider=lambda: "reviewed-0123456789abcdef01234567",
        )

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_candidate_is_session_stable_and_is_not_registered_early(self) -> None:
        fallback = self.definitions.get_workflow_version(
            workflow_key="structured-evidence", version="v1"
        )
        self.assertIsNotNone(fallback)
        candidate_session = next(
            session_id
            for index in range(10_000)
            if self.releases.select_for_session(
                workflow_key="structured-evidence", session_id=(session_id := f"synthetic-{index}")
            ).release_id
            == self.candidate.release_id
        )
        selected = self.selector.workflow_for(
            intent=Intent.STRUCTURED_METRIC,
            session_id=candidate_session,
            fallback=fallback,
        )
        self.assertEqual(selected.version, "v2")
        self.assertIs(selected.state, DefinitionState.REGISTERED)
        stored = self.definitions.get_workflow_version(
            workflow_key="structured-evidence", version="v2"
        )
        self.assertIs(stored.state, DefinitionState.DRAFT)
        self.assertEqual(
            self.selector.workflow_for(
                intent=Intent.STRUCTURED_METRIC,
                session_id=candidate_session,
                fallback=fallback,
            ).version,
            "v2",
        )
        selection = self.selector.selection_for(
            intent=Intent.STRUCTURED_METRIC,
            session_id=candidate_session,
            fallback=fallback,
        )
        self.assertEqual(selection.workflow.version, "v2")
        self.assertEqual(selection.release_ref, self.candidate.release_id)

    def test_changed_candidate_definition_falls_back_to_stable_version(self) -> None:
        fallback = self.definitions.get_workflow_version(
            workflow_key="structured-evidence", version="v1"
        )
        candidate_session = next(
            f"synthetic-{index}"
            for index in range(10_000)
            if self.releases.select_for_session(
                workflow_key="structured-evidence", session_id=f"synthetic-{index}"
            ).release_id
            == self.candidate.release_id
        )
        with self.engine.begin() as connection:
            from app.import_models import workflow_definition

            connection.execute(
                workflow_definition.update()
                .where(
                    workflow_definition.c.workflow_key == "structured-evidence",
                    workflow_definition.c.version == "v2",
                )
                .values(row_version=2)
            )
        selected = self.selector.workflow_for(
            intent=Intent.STRUCTURED_METRIC,
            session_id=candidate_session,
            fallback=fallback,
        )
        self.assertEqual(selected.version, "v1")

    def test_changed_review_contract_falls_back_to_stable_version(self) -> None:
        fallback = self.definitions.get_workflow_version(
            workflow_key="structured-evidence", version="v1"
        )
        candidate_session = next(
            f"synthetic-{index}"
            for index in range(10_000)
            if self.releases.select_for_session(
                workflow_key="structured-evidence", session_id=f"synthetic-{index}"
            ).release_id
            == self.candidate.release_id
        )
        changed_selector = ReleaseWorkflowSelector(
            release_store=self.releases,
            definition_store=self.definitions,
            reviewed_contract_ref_provider=lambda: "reviewed-fedcba9876543210fedcba98",
        )
        selected = changed_selector.workflow_for(
            intent=Intent.STRUCTURED_METRIC,
            session_id=candidate_session,
            fallback=fallback,
        )
        self.assertEqual(selected.version, "v1")


if __name__ == "__main__":
    unittest.main()
