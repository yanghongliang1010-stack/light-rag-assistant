import unittest

from app.multi_agent_control_plane import (
    AgentDefinition,
    AgentRole,
    DefinitionState,
    LocalMultiAgentControlPlane,
    ModelPolicy,
    WorkflowDefinition,
    WorkflowStepDefinition,
    build_default_control_plane,
)
from app.routing import Intent


class MultiAgentControlPlaneTests(unittest.TestCase):
    def setUp(self) -> None:
        self.control_plane = build_default_control_plane()

    def test_default_registry_has_twelve_least_privilege_agents(self) -> None:
        agents = {agent.agent_key: agent for agent in self.control_plane.list_agents()}

        self.assertEqual(len(agents), 12)
        self.assertEqual(agents["metric-evidence"].tool_names, ("query_metric",))
        self.assertEqual(
            agents["knowledge-evidence"].tool_names,
            ("search_authorized_knowledge",),
        )
        self.assertEqual(agents["explanation-composer"].tool_names, ())
        self.assertEqual(
            agents["explanation-composer"].model_policy,
            ModelPolicy.APPROVED_PROVIDER_OPTIONAL,
        )
        self.assertTrue(agents["coordinator"].can_delegate)
        self.assertTrue(all(not agent.can_write for agent in agents.values()))
        self.assertEqual(
            {agent.agent_key for agent in agents.values() if agent.can_delegate},
            {"coordinator"},
        )
        # 阶段 14：域证据 Agent 带各自域归属与唯一只读工具
        self.assertEqual(agents["finance-evidence"].domain, "finance")
        self.assertEqual(agents["finance-evidence"].tool_names, ("get_expense_snapshot",))
        self.assertEqual(agents["crm-metric-evidence"].domain, "sales_crm")
        self.assertEqual(agents["refund-evidence"].domain, "customer_service")
        self.assertEqual(agents["data-analysis-evidence"].domain, "data_analysis")
        self.assertEqual(agents["data-analysis-evidence"].tool_names, ("query_metric",))
        self.assertTrue(
            all(len(set(agent.tool_names)) == len(agent.tool_names) for agent in agents.values())
        )

    def test_default_registry_has_nine_draft_fixed_workflows(self) -> None:
        workflows = self.control_plane.list_workflows()

        self.assertEqual(len(workflows), 9)
        self.assertTrue(all(workflow.version == "v1" for workflow in workflows))
        self.assertTrue(all(workflow.state is DefinitionState.DRAFT for workflow in workflows))
        self.assertTrue(all(workflow.execution_mode == "fixed_graph" for workflow in workflows))
        by_domain = {workflow.domain for workflow in workflows}
        self.assertEqual(
            by_domain,
            {"retail_ops", "finance", "sales_crm", "customer_service", "data_analysis"},
        )

    def test_platform_status_does_not_claim_execution_engine_is_ready(self) -> None:
        status = self.control_plane.platform_status()

        self.assertEqual(status["deployment_mode"], "local_single_workspace")
        self.assertEqual(status["control_plane_state"], "ready")
        self.assertEqual(status["workflow_execution_state"], "not_implemented")
        self.assertEqual(status["registered_agent_count"], 12)
        self.assertEqual(status["registered_workflow_count"], 9)

    def test_structured_plan_selects_only_metric_path(self) -> None:
        preview = self.control_plane.preview("查询 2026-09-01 的销售额")

        self.assertEqual(preview.route_intent, Intent.STRUCTURED_METRIC)
        self.assertEqual(preview.workflow.workflow_key, "structured-evidence")  # type: ignore[union-attr]
        self.assertEqual(
            [step.agent_key for step in preview.steps],
            ["coordinator", "metric-evidence", "output-guard"],
        )
        self.assertNotIn("knowledge-evidence", {step.agent_key for step in preview.steps})
        self.assertNotIn("explanation-composer", {step.agent_key for step in preview.steps})

    def test_mixed_plan_declares_parallel_evidence_and_optional_composer(self) -> None:
        preview = self.control_plane.preview("分析 2026-09-01 的销售额业绩并给出改进")
        steps = {step.step_key: step for step in preview.steps}

        self.assertEqual(preview.route_intent, Intent.MIXED_ANALYSIS)
        self.assertEqual(steps["fetch-metric"].depends_on, ("coordinate",))
        self.assertEqual(steps["fetch-knowledge"].depends_on, ("coordinate",))
        self.assertEqual(
            set(steps["verify-evidence"].depends_on),
            {"fetch-metric", "fetch-knowledge"},
        )
        self.assertFalse(steps["compose-explanation"].required)
        self.assertEqual(steps["verify-output"].depends_on, ("compose-explanation",))

    def test_non_eligible_route_stays_with_existing_qa_core_handler(self) -> None:
        preview = self.control_plane.preview("你是什么大模型")

        self.assertEqual(preview.route_intent, Intent.SYSTEM_INFO)
        self.assertIsNone(preview.workflow)
        self.assertEqual(preview.execution_mode, "existing_qa_core_handler")
        self.assertEqual(preview.steps, ())

    def test_write_enabled_agent_is_rejected(self) -> None:
        agent = self._coordinator(can_write=True)

        with self.assertRaisesRegex(ValueError, "AGENT_WRITE_PERMISSION_FORBIDDEN"):
            LocalMultiAgentControlPlane(agents=(agent,), workflows=())

    def test_unknown_workflow_agent_is_rejected(self) -> None:
        workflow = self._workflow(
            WorkflowStepDefinition("run-step", "unknown-agent"),
        )

        with self.assertRaisesRegex(ValueError, "WORKFLOW_STEP_INVALID"):
            LocalMultiAgentControlPlane(
                agents=(self._coordinator(),),
                workflows=(workflow,),
            )

    def test_unknown_dependency_is_rejected(self) -> None:
        workflow = self._workflow(
            WorkflowStepDefinition("run-step", "coordinator", ("missing-step",)),
        )

        with self.assertRaisesRegex(ValueError, "WORKFLOW_DEPENDENCY_UNKNOWN"):
            LocalMultiAgentControlPlane(
                agents=(self._coordinator(),),
                workflows=(workflow,),
            )

    def test_dependency_cycle_is_rejected(self) -> None:
        workflow = self._workflow(
            WorkflowStepDefinition("first-step", "coordinator", ("second-step",)),
            WorkflowStepDefinition("second-step", "coordinator", ("first-step",)),
        )

        with self.assertRaisesRegex(ValueError, "WORKFLOW_DEPENDENCY_CYCLE"):
            LocalMultiAgentControlPlane(
                agents=(self._coordinator(),),
                workflows=(workflow,),
            )

    @staticmethod
    def _coordinator(*, can_write: bool = False) -> AgentDefinition:
        return AgentDefinition(
            agent_key="coordinator",
            display_name="协调器",
            description="测试协调器",
            role=AgentRole.COORDINATOR,
            version="v1",
            state=DefinitionState.REGISTERED,
            can_delegate=True,
            can_write=can_write,
        )

    @staticmethod
    def _workflow(*steps: WorkflowStepDefinition) -> WorkflowDefinition:
        return WorkflowDefinition(
            workflow_key="test-workflow",
            display_name="测试工作流",
            description="公开合成测试工作流",
            version="v1",
            state=DefinitionState.DRAFT,
            route_intents=(Intent.STRUCTURED_METRIC,),
            steps=steps,
        )


if __name__ == "__main__":
    unittest.main()
