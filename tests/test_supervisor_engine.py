"""Supervisor 模式（固定图优先 + 受限委派）的公开合成回归。"""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from app.memory import ConversationMemory
from app.multi_agent_control_plane import (
    AgentDefinition,
    AgentRole,
    DefinitionState,
    LocalMultiAgentControlPlane,
    ModelPolicy,
    WorkflowDefinition,
    build_default_control_plane,
)
from app.multi_agent_engine import FixedGraphExecutionEngine
from app.structured_metrics import MetricName, MetricQueryPlan, MetricQueryResult
from app.supervisor_engine import (
    SupervisorExecutionEngine,
    SupervisorNotDelegable,
)
from app.tool_registry import (
    ExpenseSnapshotToolInput,
    ProductToolInput,
    ToolDefinition,
    ToolRegistry,
    ToolResult,
)


class _MetricsStub:
    def execute_question(self, question: str) -> MetricQueryResult:
        del question
        return MetricQueryResult(
            plan=MetricQueryPlan(
                metric=MetricName.SALES_AMOUNT,
                business_dates=(date(2026, 1, 14),),
                source_system="public-synthetic",
            ),
            data_version_id="data-id",
            data_version_key="data-v1",
            values_by_date=((date(2026, 1, 14), Decimal("190.00")),),
        )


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


class _ProductRegistry(ToolRegistry):
    """只注册 get_product 并返回固定公开商品，不触碰真实目录。"""

    def __init__(self) -> None:
        super().__init__()
        self.register(
            ToolDefinition(
                name="get_product",
                description="按商品编号读取商品名称、价格、库存和状态。",
                input_model=ProductToolInput,
                handler=lambda input_value: ToolResult(
                    True,
                    "get_product",
                    data={
                        "name": "合成马克杯",
                        "price": "60.00",
                        "stock": "12",
                        "status": "在售",
                    },
                ),
            )
        )


class SupervisorExecutionEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        plane = build_default_control_plane()
        product_agent = AgentDefinition(
            "product-catalog",
            "商品目录 Agent",
            "按编号读取只读商品目录字段。",
            AgentRole.EVIDENCE_SPECIALIST,
            "v1",
            DefinitionState.REGISTERED,
            tool_names=("get_product",),
            model_policy=ModelPolicy.DETERMINISTIC_ONLY,
        )
        self.plane = LocalMultiAgentControlPlane(
            agents=plane.list_agents() + (product_agent,),
            workflows=plane.list_workflows(),
        )
        self.memory = ConversationMemory()
        self.fixed_engine = FixedGraphExecutionEngine(
            control_plane=self.plane,
            structured_metrics=_MetricsStub(),
            authorized_rag=None,
            memory=self.memory,
        )

    def _supervisor(self) -> SupervisorExecutionEngine:
        return SupervisorExecutionEngine(
            control_plane=self.plane,
            fixed_engine=self.fixed_engine,
            tool_registry=_ProductRegistry(),
            memory=self.memory,
        )

    def test_registered_fixed_graph_wins_before_delegation(self) -> None:
        registered_plane = LocalMultiAgentControlPlane(
            agents=self.plane.list_agents(),
            workflows=(_registered(self.plane, "structured-evidence"),),
        )
        engine = SupervisorExecutionEngine(
            control_plane=registered_plane,
            fixed_engine=FixedGraphExecutionEngine(
                control_plane=registered_plane,
                structured_metrics=_MetricsStub(),
                authorized_rag=None,
                memory=self.memory,
            ),
            tool_registry=_ProductRegistry(),
            memory=self.memory,
        )

        outcome = engine.run(session_id="s1", question="比较 2026-01-14 与 2026-01-15 的销售额")

        self.assertEqual(outcome.result.answer_mode, "controlled_metric")
        self.assertEqual(outcome.trace.workflow_key, "structured-evidence")
        self.assertNotEqual(outcome.trace.execution_mode, "supervisor_delegation")

    def test_unregistered_product_domain_delegates_to_registered_agent(self) -> None:
        outcome = self._supervisor().run(session_id="s1", question="P1001 多少钱？")

        self.assertEqual(outcome.result.answer_mode, "supervised_tool")
        self.assertIn("product-catalog", outcome.result.answer)
        self.assertIn("合成马克杯", outcome.result.answer)
        self.assertEqual(outcome.trace.execution_mode, "supervisor_delegation")
        self.assertEqual(outcome.trace.steps[0].agent_key, "product-catalog")

    def test_missing_delegation_agent_raises_not_delegable(self) -> None:
        plane_without_agent = LocalMultiAgentControlPlane(
            agents=build_default_control_plane().list_agents(),
            workflows=build_default_control_plane().list_workflows(),
        )
        engine = SupervisorExecutionEngine(
            control_plane=plane_without_agent,
            fixed_engine=FixedGraphExecutionEngine(
                control_plane=plane_without_agent,
                structured_metrics=_MetricsStub(),
                authorized_rag=None,
                memory=self.memory,
            ),
            tool_registry=_ProductRegistry(),
            memory=self.memory,
        )
        with self.assertRaisesRegex(SupervisorNotDelegable, "NO_DELEGATION_AGENT"):
            engine.run(session_id="s1", question="P1001 多少钱？")

    def test_unmapped_domain_is_not_delegable(self) -> None:
        with self.assertRaisesRegex(SupervisorNotDelegable, "UNMAPPED_DOMAIN"):
            self._supervisor().run(session_id="s1", question="帮我取消订单")

    def test_tool_failure_is_not_delegable(self) -> None:
        failing = ToolRegistry()
        failing.register(
            ToolDefinition(
                name="get_product",
                description="按商品编号读取商品名称、价格、库存和状态。",
                input_model=ProductToolInput,
                handler=lambda input_value: ToolResult(
                    False, "get_product", error_code="PRODUCT_NOT_FOUND"
                ),
            )
        )
        engine = SupervisorExecutionEngine(
            control_plane=self.plane,
            fixed_engine=self.fixed_engine,
            tool_registry=failing,
            memory=self.memory,
        )
        with self.assertRaisesRegex(SupervisorNotDelegable, "TOOL_RESULT_UNSUCCESSFUL"):
            engine.run(session_id="s1", question="P1001 多少钱？")

    # ---- 阶段 14：域单据快照委派与域指标非委派边界 ----

    def test_unregistered_expense_domain_delegates_to_registered_agent(self) -> None:
        plane, engine = self._snapshot_supervisor("get_expense_snapshot")
        outcome = engine.run(session_id="s1", question="报销单 EXP-10001 的进度")

        self.assertEqual(outcome.result.answer_mode, "supervised_tool")
        self.assertIn("expense-evidence", outcome.result.answer)
        self.assertIn("报销单快照", outcome.result.answer)
        self.assertEqual(outcome.trace.steps[0].agent_key, "expense-evidence")

    def test_domain_snapshot_without_matching_number_is_not_delegable(self) -> None:
        # 无单据编号的问题不会命中域查询意图（回退知识问答域），委派不可达。
        _, engine = self._snapshot_supervisor("get_refund_snapshot")
        with self.assertRaisesRegex(SupervisorNotDelegable, "UNMAPPED_DOMAIN"):
            engine.run(session_id="s1", question="退款单 的进度")

    def test_finance_metric_without_registered_workflow_is_not_delegable(self) -> None:
        with self.assertRaisesRegex(SupervisorNotDelegable, "UNMAPPED_DOMAIN"):
            self._supervisor().run(session_id="s1", question="2026-01-15 的报销金额")

    def _snapshot_supervisor(
        self, tool_name: str
    ) -> tuple[LocalMultiAgentControlPlane, SupervisorExecutionEngine]:
        agent = AgentDefinition(
            "expense-evidence",
            "报销单证据 Agent",
            "按编号读取受控报销单快照字段。",
            AgentRole.EVIDENCE_SPECIALIST,
            "v1",
            DefinitionState.REGISTERED,
            tool_names=(tool_name,),
            model_policy=ModelPolicy.DETERMINISTIC_ONLY,
        )
        plane = LocalMultiAgentControlPlane(
            agents=build_default_control_plane().list_agents() + (agent,),
            workflows=build_default_control_plane().list_workflows(),
        )
        fixed_engine = FixedGraphExecutionEngine(
            control_plane=plane,
            structured_metrics=_MetricsStub(),
            authorized_rag=None,
            memory=self.memory,
        )
        registry = ToolRegistry()
        registry.register(
            ToolDefinition(
                name=tool_name,
                description="按单据编号读取受控快照。",
                input_model=ExpenseSnapshotToolInput,
                handler=lambda input_value: ToolResult(
                    True, tool_name, data={"kind_label": "报销单"}
                ),
            )
        )
        supervisor = SupervisorExecutionEngine(
            control_plane=plane,
            fixed_engine=fixed_engine,
            tool_registry=registry,
            memory=self.memory,
        )
        return plane, supervisor


if __name__ == "__main__":
    unittest.main()
