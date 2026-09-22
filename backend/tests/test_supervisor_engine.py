# =============================================================================
# QA Core 模块说明：backend/tests/test_supervisor_engine.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Supervisor 模式（固定图优先 + 受限委派）的公开合成回归。"""

from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from app.memory import ConversationMemory
from app.multi_agent_control_plane import (
    DefinitionState,
    LocalMultiAgentControlPlane,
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
    InventoryListToolInput,
    ProductPerformanceToolInput,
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
    """注册商品资料与经营快照工具，均返回固定公开合成数据。"""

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
                        "product_id": "P1001",
                        "name": "合成马克杯",
                        "price": "60.00",
                        "stock": "12",
                        "status": "在售",
                    },
                ),
            )
        )
        self.register(
            ToolDefinition(
                name="list_inventory",
                description="读取公开合成库存快照。",
                input_model=InventoryListToolInput,
                handler=lambda input_value: ToolResult(
                    True,
                    "list_inventory",
                    data={
                        "items": [
                            {
                                "product_id": "P1001",
                                "name": "合成马克杯",
                                "stock": 12,
                                "status": "在售",
                            }
                        ],
                        "data_version_key": "public-synthetic-v1",
                        "source_system": "public-synthetic-catalog",
                    },
                ),
            )
        )
        self.register(
            ToolDefinition(
                name="get_product_performance",
                description="按商品编号读取已发布商品级经营快照。",
                input_model=ProductPerformanceToolInput,
                handler=lambda input_value: ToolResult(
                    True,
                    "get_product_performance",
                    data={
                        "product_id": "P1001",
                        "business_date_start": "2026-01-14",
                        "business_date_end": "2026-01-15",
                        "paid_sales_quantity": 3,
                        "paid_sales_amount": "180.00",
                        "currency": "CNY",
                        "data_version_key": "public-synthetic-v1",
                    },
                ),
            )
        )


class _RunRecorder:
    """测试用记录器：捕获每次保存，但不写入数据库。"""

    def __init__(self) -> None:
        self.outcomes = []

    def save(self, outcome) -> str:
        self.outcomes.append(outcome)
        return str(len(self.outcomes))


class SupervisorExecutionEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plane = build_default_control_plane()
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

    def test_delegated_product_query_records_the_actual_tool_name(self) -> None:
        outcome = self._supervisor().run(
            session_id="s-tool-trace",
            question="查询 P1001 商品价格",
        )

        self.assertEqual(outcome.result.tool_name, "get_product")
        self.assertEqual(outcome.trace.steps[0].step_key, "get_product")

    def test_fixed_graph_is_recorded_once_when_called_through_supervisor(self) -> None:
        registered_plane = LocalMultiAgentControlPlane(
            agents=self.plane.list_agents(),
            workflows=(_registered(self.plane, "structured-evidence"),),
        )
        recorder = _RunRecorder()
        engine = SupervisorExecutionEngine(
            control_plane=registered_plane,
            fixed_engine=FixedGraphExecutionEngine(
                control_plane=registered_plane,
                structured_metrics=_MetricsStub(),
                authorized_rag=None,
                memory=self.memory,
                run_recorder=recorder,
            ),
            tool_registry=_ProductRegistry(),
            memory=self.memory,
            recorder=recorder,
        )

        outcome = engine.run(session_id="s1", question="比较 2026-01-14 与 2026-01-15 的销售额")

        self.assertEqual(outcome.trace.execution_mode, "fixed_graph")
        self.assertEqual(len(recorder.outcomes), 1)

    def test_unregistered_product_domain_delegates_to_registered_agent(self) -> None:
        outcome = self._supervisor().run(session_id="s1", question="P1001 多少钱？")

        self.assertEqual(outcome.result.answer_mode, "supervised_tool")
        self.assertIn("product-evidence", outcome.result.answer)
        self.assertIn("合成马克杯", outcome.result.answer)
        self.assertEqual(outcome.trace.execution_mode, "supervisor_delegation")
        self.assertEqual(outcome.trace.steps[0].agent_key, "product-evidence")

    def test_inventory_list_delegates_without_requiring_a_product_id(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "QA_CORE_ENV": "pilot",
                "QA_CORE_PILOT_MOCK_TOOLS_ENABLED": "true",
            },
            clear=True,
        ):
            outcome = self._supervisor().run(
                session_id="s-inventory", question="库存还剩哪些商品？"
            )

        self.assertEqual(outcome.result.answer_mode, "supervised_tool")
        self.assertEqual(outcome.result.tool_name, "list_inventory")
        self.assertIn("P1001 合成马克杯（库存 12）", outcome.result.answer)
        self.assertEqual(outcome.trace.steps[0].agent_key, "product-evidence")

    def test_product_analysis_runs_two_tools_and_resolves_follow_up_context(self) -> None:
        engine = self._supervisor()
        engine.run(session_id="s1", question="P1001 多少钱？")

        outcome = engine.run(session_id="s1", question="帮我分析一下这个商品怎么卖得更好")

        self.assertEqual(outcome.result.answer_mode, "product_analysis")
        self.assertEqual(outcome.result.tool_names, ("get_product", "get_product_performance"))
        self.assertIn("P1001", outcome.result.resolved_question)
        self.assertEqual(outcome.trace.execution_mode, "supervisor_delegation")
        self.assertEqual(
            [step.step_key for step in outcome.trace.steps], list(outcome.result.tool_names)
        )
        self.assertTrue(all(step.agent_key == "product-evidence" for step in outcome.trace.steps))

    def test_missing_delegation_agent_raises_not_delegable(self) -> None:
        plane_without_agent = LocalMultiAgentControlPlane(
            agents=tuple(
                agent
                for agent in build_default_control_plane().list_agents()
                if agent.agent_key != "product-evidence"
            ),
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
        self.assertIn("finance-evidence", outcome.result.answer)
        self.assertIn("报销单快照", outcome.result.answer)
        self.assertEqual(outcome.trace.steps[0].agent_key, "finance-evidence")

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
        default_plane = build_default_control_plane()
        default_agent = next(
            agent for agent in default_plane.list_agents() if agent.agent_key == "finance-evidence"
        )
        # 保持同一个有运行时 Skill 的已注册 Agent，只替换测试用快照工具；
        # 不能把相同 agent_key 再次注册进控制面。
        agent = replace(default_agent, tool_names=(tool_name,))
        plane = LocalMultiAgentControlPlane(
            agents=tuple(
                agent if item.agent_key == agent.agent_key else item
                for item in default_plane.list_agents()
            ),
            workflows=default_plane.list_workflows(),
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
