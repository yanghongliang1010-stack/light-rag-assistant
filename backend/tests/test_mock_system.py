# =============================================================================
# QA Core 模块说明：backend/tests/test_mock_system.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""本地 Mock 业务适配层：只验证公开合成夹具与受控工具链。"""

from __future__ import annotations

import os
import unittest
from dataclasses import replace
from unittest.mock import patch

from app.memory import ConversationMemory
from app.mock_system import (
    build_mock_system_services,
    mock_system_from_environment,
    pilot_mock_tools_from_environment,
)
from app.multi_agent_control_plane import (
    DefinitionState,
    LocalMultiAgentControlPlane,
    build_default_control_plane,
)
from app.multi_agent_engine import FixedGraphExecutionEngine
from app.supervisor_engine import SupervisorExecutionEngine
from app.tool_registry import ToolAccessContext, ToolResult, create_read_only_tool_registry


class MockSystemTests(unittest.TestCase):
    def setUp(self) -> None:
        self.services = build_mock_system_services()
        self.registry = create_read_only_tool_registry(
            commerce=self.services.commerce,
            structured_metrics=self.services.retail_metrics,
            authorized_rag=self.services.authorized_rag,
            finance_metrics=self.services.domain_services.finance_metrics,
            crm_metrics=self.services.domain_services.crm_metrics,
            snapshot_services=self.services.domain_services.snapshot_services,
            product_performance=self.services.product_performance,
        )
        self.owner = ToolAccessContext(actor_role="owner", read_only=True)

    def test_all_read_only_tools_return_public_synthetic_results(self) -> None:
        scenarios = (
            ("get_product", {"product_id": "P1001"}, "轻羽降噪耳机"),
            ("get_product_performance", {"product_id": "P1001"}, "5586.00"),
            ("get_order_snapshot", {"order_id": "ORD-10001"}, "运输中"),
            (
                "query_metric",
                {"metric": "sales_amount", "business_dates": ["2026-01-14"]},
                "190.00 CNY",
            ),
            (
                "query_finance_metric",
                {"metric": "expense_amount", "business_dates": ["2026-01-15"]},
                "1610.00 CNY",
            ),
            (
                "query_crm_metric",
                {"metric": "pipeline_amount", "business_dates": ["2026-01-15"]},
                "43000.00 CNY",
            ),
            ("search_authorized_knowledge", {"question": "报销单快照字段"}, "公开合成"),
            ("get_expense_snapshot", {"expense_id": "EXP-10001"}, "860.00"),
            ("get_lead_snapshot", {"lead_id": "LEAD-10001"}, "25000.00"),
            ("get_refund_snapshot", {"refund_id": "RFD-10001"}, "110.00"),
        )

        for tool_name, arguments, expected in scenarios:
            with self.subTest(tool_name=tool_name):
                result = self.registry.execute(tool_name, arguments, context=self.owner)
                self.assertTrue(result.success)
                self.assertEqual(result.tool_name, tool_name)
                self.assertIn(expected, str(result.data))
        self.assertEqual(
            self.services.retail_metrics.data_version_key,
            "public-synthetic-2026-01-v1",
        )

    def test_mock_is_explicit_and_rejected_outside_dev_test(self) -> None:
        with patch.dict(
            os.environ,
            {"QA_CORE_MOCK_SYSTEM_ENABLED": "true", "QA_CORE_ENV": "test"},
            clear=True,
        ):
            self.assertIsNotNone(mock_system_from_environment())
        with patch.dict(
            os.environ,
            {"QA_CORE_MOCK_SYSTEM_ENABLED": "true", "QA_CORE_ENV": "pilot"},
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "MOCK_SYSTEM_ENVIRONMENT_FORBIDDEN"):
                mock_system_from_environment()

    def test_pilot_tool_mock_requires_pilot_and_keeps_a_distinct_switch(self) -> None:
        with patch.dict(
            os.environ,
            {
                "QA_CORE_PILOT_MOCK_TOOLS_ENABLED": "true",
                "QA_CORE_ENV": "pilot",
            },
            clear=True,
        ):
            self.assertIsNotNone(pilot_mock_tools_from_environment())
        with patch.dict(
            os.environ,
            {
                "QA_CORE_PILOT_MOCK_TOOLS_ENABLED": "true",
                "QA_CORE_ENV": "test",
            },
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "PILOT_MOCK_TOOLS_ENVIRONMENT_REQUIRED"):
                pilot_mock_tools_from_environment()

    def test_default_supervisor_agent_delegates_to_mock_snapshot_tool(self) -> None:
        plane = build_default_control_plane()
        memory = ConversationMemory()
        engine = SupervisorExecutionEngine(
            control_plane=plane,
            fixed_engine=FixedGraphExecutionEngine(
                control_plane=plane,
                structured_metrics=self.services.retail_metrics,
                authorized_rag=self.services.authorized_rag,
                memory=memory,
                finance_metrics=self.services.domain_services.finance_metrics,
                crm_metrics=self.services.domain_services.crm_metrics,
                snapshot_services=self.services.domain_services.snapshot_services,
            ),
            tool_registry=self.registry,
            memory=memory,
        )

        outcome = engine.run(session_id="mock-e2e", question="报销单 EXP-10001 的审批进度")

        self.assertEqual(outcome.result.answer_mode, "supervised_tool")
        self.assertEqual(outcome.result.tool_name, "get_expense_snapshot")
        self.assertIn("finance-evidence", outcome.result.answer)
        self.assertIn("报销金额=860.00", outcome.result.answer)
        self.assertEqual(outcome.trace.steps[0].agent_key, "finance-evidence")

    def test_registered_fixed_graph_executes_through_agent_scoped_tool_gateway(self) -> None:
        base = build_default_control_plane()
        source = next(
            workflow
            for workflow in base.list_workflows()
            if workflow.workflow_key == "structured-evidence"
        )
        plane = LocalMultiAgentControlPlane(
            agents=base.list_agents(),
            workflows=(replace(source, state=DefinitionState.REGISTERED),),
        )
        engine = FixedGraphExecutionEngine(
            control_plane=plane,
            structured_metrics=self.services.retail_metrics,
            authorized_rag=self.services.authorized_rag,
            memory=ConversationMemory(),
            tool_registry=self.registry,
        )

        with patch.object(self.registry, "execute", wraps=self.registry.execute) as execute:
            outcome = engine.run(session_id="gateway-fixed-graph", question="2026-01-14 的销售额")

        self.assertEqual(outcome.result.answer_mode, "controlled_metric")
        fetch = next(step for step in outcome.trace.steps if step.step_key == "fetch-metric")
        self.assertEqual(fetch.tool_name, "query_metric")
        self.assertEqual(execute.call_count, 1)
        tool_name, arguments = execute.call_args.args
        context = execute.call_args.kwargs["context"]
        self.assertEqual(tool_name, "query_metric")
        self.assertEqual(arguments["metric"], "sales_amount")
        self.assertEqual(context.agent_key, "metric-evidence")
        self.assertTrue(context.require_agent_policy)
        self.assertEqual(context.allowed_tool_names, frozenset({"query_metric"}))

    def test_read_only_evidence_step_retries_once_for_transient_gateway_failure(self) -> None:
        base = build_default_control_plane()
        source = next(
            workflow
            for workflow in base.list_workflows()
            if workflow.workflow_key == "structured-evidence"
        )
        plane = LocalMultiAgentControlPlane(
            agents=base.list_agents(),
            workflows=(replace(source, state=DefinitionState.REGISTERED),),
        )
        engine = FixedGraphExecutionEngine(
            control_plane=plane,
            structured_metrics=self.services.retail_metrics,
            authorized_rag=self.services.authorized_rag,
            memory=ConversationMemory(),
            tool_registry=self.registry,
        )
        original_execute = self.registry.execute
        attempts = 0

        def flaky_execute(*args, **kwargs):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                return ToolResult(
                    success=False,
                    tool_name="query_metric",
                    error_code="TOOL_EXECUTION_UNAVAILABLE",
                )
            return original_execute(*args, **kwargs)

        with patch.object(self.registry, "execute", side_effect=flaky_execute):
            outcome = engine.run(session_id="gateway-retry", question="2026-01-14 的销售额")

        fetch = next(step for step in outcome.trace.steps if step.step_key == "fetch-metric")
        self.assertEqual(outcome.result.answer_mode, "controlled_metric")
        self.assertEqual(attempts, 2)
        self.assertEqual(fetch.retry_count, 1)
        self.assertEqual(outcome.trace.retry_count, 1)


if __name__ == "__main__":
    unittest.main()
