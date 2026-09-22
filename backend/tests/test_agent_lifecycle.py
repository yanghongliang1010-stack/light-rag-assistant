# =============================================================================
# QA Core 模块说明：backend/tests/test_agent_lifecycle.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""公开合成 Agent/Skill 生命周期回归。"""

from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta

from app import (
    execution_records,  # noqa: F401 - register shared execution FK for isolated metadata tests
)
from app.agent_lifecycle import AgentLifecycleService
from app.auth_bootstrap import metadata
from app.multi_agent_control_plane import DefinitionState
from app.multi_agent_store import MultiAgentDefinitionStore, MultiAgentStoreError
from app.release_governance import ReleaseGovernanceStore
from sqlalchemy import create_engine


class AgentLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 9, 14, 12, tzinfo=UTC)
        self.engine = create_engine("sqlite://")
        metadata.create_all(self.engine)
        self.definitions = MultiAgentDefinitionStore(self.engine)
        self.definitions.ensure_seeded()
        self.releases = ReleaseGovernanceStore(self.engine, clock=lambda: self.now)
        self.service = AgentLifecycleService(
            definition_store=self.definitions,
            release_store=self.releases,
            reviewed_contract_ref_provider=lambda: "reviewed-0123456789abcdef01234567",
            clock=lambda: self.now,
        )

    def tearDown(self) -> None:
        self.engine.dispose()

    def _baseline_and_candidate(self):
        stable = self.definitions.get_agent_version(agent_key="product-evidence", version="v1")
        self.assertIsNotNone(stable)
        self.service.bootstrap_baseline(
            agent=stable,
            baseline_ref="eval-public-synthetic-v1",
            actor="owner.admin",
            baseline_summary={"case_count": 7},
        )
        draft = self.service.create_metadata_draft(
            agent_key="product-evidence",
            source_version="v1",
            version="v2",
            display_name="商品证据 Agent（修订）",
            description="仅修订展示说明的公开合成生命周期草稿。",
        )
        effective = self.now + timedelta(minutes=5)
        candidate = self.service.create_candidate(
            agent=draft,
            baseline_ref="eval-public-synthetic-v1",
            effective_from=effective,
        )
        for gate in ("agent_evaluation", "tool_permission", "security", "regression"):
            candidate = self.releases.record_gate(
                release_id=candidate.release_id,
                gate=gate,
                passed=True,
                summary={"suite": "public-synthetic"},
                expected_row_version=candidate.row_version,
            )
        candidate = self.releases.request_approval(
            release_id=candidate.release_id, expected_row_version=candidate.row_version
        )
        candidate = self.releases.approve(
            release_id=candidate.release_id,
            username="owner.admin",
            expected_row_version=candidate.row_version,
        )
        candidate = self.releases.set_rollout(
            release_id=candidate.release_id,
            percent=10,
            expected_row_version=candidate.row_version,
        )
        return draft, candidate, effective

    def test_draft_inherits_skill_tool_and_read_only_contract(self) -> None:
        source = self.definitions.get_agent_version(agent_key="product-evidence", version="v1")
        draft = self.service.create_metadata_draft(
            agent_key="product-evidence",
            source_version="v1",
            version="v2",
            display_name="商品证据 Agent（说明修订）",
            description="只修改名称与说明。",
        )
        self.assertEqual(draft.state, DefinitionState.DRAFT)
        self.assertEqual(draft.skill_names, source.skill_names)
        self.assertEqual(draft.tool_names, source.tool_names)
        self.assertFalse(draft.can_write)

    def test_canary_waits_for_effective_time_and_keeps_session_stable(self) -> None:
        draft, candidate, effective = self._baseline_and_candidate()
        fallback = self.definitions.control_plane()
        before, release_ref = self.service.control_plane_for_session(
            fallback=fallback, session_id="synthetic-agent-session"
        )
        self.assertEqual(release_ref, None)
        self.assertEqual(
            next(
                item for item in before.list_agents() if item.agent_key == draft.agent_key
            ).version,
            "v1",
        )
        self.now = effective
        session_id = next(
            f"agent-synthetic-{index}"
            for index in range(10_000)
            if self.releases.select_for_session(
                workflow_key=self.releases.agent_subject_key("product-evidence"),
                session_id=f"agent-synthetic-{index}",
            ).release_id
            == candidate.release_id
        )
        selected, release_ref = self.service.control_plane_for_session(
            fallback=fallback, session_id=session_id
        )
        self.assertEqual(release_ref, candidate.release_id)
        self.assertEqual(
            next(
                item for item in selected.list_agents() if item.agent_key == draft.agent_key
            ).version,
            "v2",
        )
        stored = self.definitions.get_agent_version(agent_key="product-evidence", version="v2")
        self.assertIs(stored.state, DefinitionState.DRAFT)

    def test_promotion_and_automatic_rollback_switch_registered_agent_versions(self) -> None:
        _, candidate, effective = self._baseline_and_candidate()
        self.now = effective
        for percent in (25, 50, 100):
            candidate = self.releases.set_rollout(
                release_id=candidate.release_id,
                percent=percent,
                expected_row_version=candidate.row_version,
            )
        candidate = self.releases.activate_candidate(
            release_id=candidate.release_id, expected_row_version=candidate.row_version
        )
        self.assertEqual(candidate.state, "active")
        self.assertEqual(
            self.definitions.control_plane()._agents["product-evidence"].version,
            "v2",
        )
        for _ in range(3):
            candidate = self.releases.record_health(
                release_id=candidate.release_id,
                healthy=False,
                reason_code="PUBLIC_SYNTHETIC_HEALTH_FAILED",
            )
        self.assertEqual(candidate.state, "rolled_back")
        self.assertEqual(
            self.definitions.control_plane()._agents["product-evidence"].version,
            "v1",
        )

    def test_direct_draft_cannot_change_skill_or_tool_permission(self) -> None:
        source = self.definitions.get_agent_version(agent_key="product-evidence", version="v1")
        changed = source.__class__(
            **{**source.__dict__, "version": "v2", "state": DefinitionState.DRAFT, "tool_names": ()}
        )
        with self.assertRaisesRegex(MultiAgentStoreError, "AGENT_CAPABILITY_MUTATION_FORBIDDEN"):
            self.definitions.validate_agent_draft(changed)


if __name__ == "__main__":
    unittest.main()
