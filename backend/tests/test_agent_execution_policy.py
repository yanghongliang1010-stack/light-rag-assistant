# =============================================================================
# QA Core 模块说明：backend/tests/test_agent_execution_policy.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Agent 策略必须从注册表和 Skill 编译，且不可扩大工具权限。"""

from __future__ import annotations

import unittest

from app.agent_execution_policy import AgentExecutionPolicyResolver
from app.multi_agent_control_plane import build_default_control_plane
from app.routing import Intent


class AgentExecutionPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.resolver = AgentExecutionPolicyResolver(build_default_control_plane())

    def test_product_analysis_binds_one_agent_two_skills_and_two_tools(self) -> None:
        policy = self.resolver.resolve_for_intent(Intent.PRODUCT_ANALYSIS)

        self.assertEqual(policy.agent_key, "product-evidence")
        self.assertEqual(
            policy.allowed_tool_names, frozenset({"get_product", "get_product_performance"})
        )
        self.assertEqual(len(policy.skill_revisions), 2)
        self.assertEqual(len(policy.runtime_rules), 2)
        context = policy.tool_context()
        self.assertTrue(context.require_agent_policy)
        self.assertEqual(context.agent_key, "product-evidence")

    def test_order_tool_has_a_real_agent_owner(self) -> None:
        policy = self.resolver.resolve_for_intent(Intent.ORDER_QUERY)

        self.assertEqual(policy.agent_key, "product-evidence")
        self.assertEqual(policy.allowed_tool_names, frozenset({"get_order_snapshot"}))

    def test_inventory_list_is_limited_to_product_evidence_agent(self) -> None:
        policy = self.resolver.resolve_for_intent(Intent.INVENTORY_QUERY)

        self.assertEqual(policy.agent_key, "product-evidence")
        self.assertEqual(policy.allowed_tool_names, frozenset({"list_inventory"}))

    def test_general_knowledge_cannot_gain_tools_from_skill_rules(self) -> None:
        policy = self.resolver.resolve_for_intent(Intent.KNOWLEDGE_QA)

        self.assertEqual(policy.agent_key, "coordinator")
        self.assertEqual(policy.allowed_tool_names, frozenset())
        self.assertIn("不调用工具", policy.runtime_instruction())


if __name__ == "__main__":
    unittest.main()
