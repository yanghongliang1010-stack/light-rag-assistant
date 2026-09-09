"""Agent/Workflow 定义持久化的公开合成回归。"""

from __future__ import annotations

import unittest
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import create_engine, select

from app.auth_bootstrap import metadata
from app.import_models import agent_definition, workflow_definition
from app.multi_agent_control_plane import (
    DOMAIN_RETAIL_OPS,
    AgentDefinition,
    AgentRole,
    DefinitionState,
    Intent,
    WorkflowDefinition,
    WorkflowStepDefinition,
)
from app.multi_agent_store import (
    MultiAgentDefinitionStore,
    MultiAgentStoreError,
    _agent_to_row,
)


class MultiAgentDefinitionStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite://")
        metadata.create_all(self.engine)
        self.store = MultiAgentDefinitionStore(self.engine)

    def _draft_workflow(
        self, *, workflow_key: str = "extra-evidence", version: str = "v1"
    ) -> WorkflowDefinition:
        return WorkflowDefinition(
            workflow_key=workflow_key,
            display_name="附加证据流",
            description="用于测试的公开合成工作流。",
            version=version,
            state=DefinitionState.DRAFT,
            route_intents=(Intent.SYSTEM_INFO,),
            steps=(
                WorkflowStepDefinition(step_key="coordinate", agent_key="coordinator"),
                WorkflowStepDefinition(
                    step_key="fetch-metric",
                    agent_key="metric-evidence",
                    depends_on=("coordinate",),
                ),
                WorkflowStepDefinition(
                    step_key="verify-output",
                    agent_key="output-guard",
                    depends_on=("fetch-metric",),
                ),
            ),
        )

    def test_seed_writes_twelve_agents_and_nine_draft_workflows_and_is_idempotent(self) -> None:
        first_inserts = self.store.seed_missing_defaults()
        second_inserts = self.store.seed_missing_defaults()

        agents = self.store.list_agents()
        workflows = self.store.list_workflows()
        self.assertEqual(first_inserts, 21)  # 12 Agent + 9 工作流
        self.assertEqual(second_inserts, 0)
        self.assertEqual(len(agents), 12)
        self.assertEqual(len(workflows), 9)
        self.assertTrue(all(agent.state is DefinitionState.REGISTERED for agent in agents))
        self.assertTrue(all(workflow.state is DefinitionState.DRAFT for workflow in workflows))

    def test_seed_only_inserts_missing_keys_and_never_overwrites_registered(self) -> None:
        self.store.seed_missing_defaults()
        self.store.publish_workflow(workflow_key="structured-evidence")

        # 再 seed：registered 的原行不被触碰，返回 0。
        self.assertEqual(self.store.seed_missing_defaults(), 0)
        workflows = self.store.list_workflows()
        by_key = {workflow.workflow_key: workflow for workflow in workflows}
        self.assertEqual(by_key["structured-evidence"].state, DefinitionState.REGISTERED)

    def test_seed_on_prepopulated_table_only_gains_missing_domain_keys(self) -> None:
        """模拟旧 Pilot：含自定义定义的非空表，seed 后仅补齐缺失默认键。"""
        legacy_agent = AgentDefinition(
            "legacy-evidence",
            "旧版证据 Agent",
            "旧版本地注册定义。",
            AgentRole.EVIDENCE_SPECIALIST,
            "v1",
            DefinitionState.REGISTERED,
            domain=DOMAIN_RETAIL_OPS,
        )
        with self.engine.begin() as connection:
            connection.execute(
                agent_definition.insert().values(**_agent_to_row(legacy_agent, datetime.now(UTC)))
            )
        inserted = self.store.seed_missing_defaults()
        self.assertEqual(inserted, 21)  # 12 Agent 键 + 9 工作流键，legacy 行未受影响
        agents = {agent.agent_key for agent in self.store.list_agents()}
        workflows = {workflow.workflow_key for workflow in self.store.list_workflows()}
        self.assertIn("legacy-evidence", agents)
        self.assertIn("finance-evidence", agents)
        self.assertEqual(len(workflows), 9)

    def test_registry_round_trips_definitions_and_indexes_published_workflow(self) -> None:
        self.store.ensure_seeded()
        self.store.create_workflow_draft(self._draft_workflow())

        plane = self.store.control_plane()
        by_key = {workflow.workflow_key: workflow for workflow in plane.list_workflows()}
        self.assertIn("extra-evidence", by_key)
        preview = plane.preview("你是什么模型？")
        self.assertEqual(preview.route_intent, Intent.SYSTEM_INFO)
        self.assertEqual(preview.workflow.workflow_key, "extra-evidence")

    def test_same_key_and_version_draft_is_rejected_as_duplicate(self) -> None:
        self.store.ensure_seeded()
        self.store.create_workflow_draft(self._draft_workflow())
        with self.assertRaisesRegex(MultiAgentStoreError, "WORKFLOW_KEY_VERSION_EXISTS"):
            self.store.create_workflow_draft(self._draft_workflow())

    def test_publish_promotes_latest_draft_to_registered(self) -> None:
        self.store.ensure_seeded()
        self.store.create_workflow_draft(self._draft_workflow())
        definition_id = self.store.publish_workflow(workflow_key="extra-evidence")

        with self.engine.connect() as connection:
            state = connection.execute(
                select(workflow_definition.c.state).where(
                    workflow_definition.c.definition_id == definition_id
                )
            ).scalar_one()
        self.assertEqual(state, "registered")
        with self.assertRaisesRegex(MultiAgentStoreError, "WORKFLOW_ALREADY_REGISTERED"):
            self.store.publish_workflow(workflow_key="extra-evidence")

    def test_publish_detects_optimistic_concurrency_conflict(self) -> None:
        self.store.ensure_seeded()
        self.store.create_workflow_draft(self._draft_workflow())
        with self.engine.begin() as connection:
            connection.execute(
                workflow_definition.update()
                .where(workflow_definition.c.workflow_key == "extra-evidence")
                .values(row_version=99)
            )
        with self.assertRaisesRegex(MultiAgentStoreError, "OPTIMISTIC_CONFLICT"):
            self.store.publish_workflow_version(
                workflow_key="extra-evidence", expected_row_version=1
            )

    def test_publish_unknown_workflow_is_rejected(self) -> None:
        self.store.ensure_seeded()
        with self.assertRaisesRegex(MultiAgentStoreError, "WORKFLOW_NOT_FOUND"):
            self.store.publish_workflow(workflow_key=str(uuid4()))


if __name__ == "__main__":
    unittest.main()
