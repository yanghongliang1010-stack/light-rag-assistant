# =============================================================================
# QA Core 模块说明：backend/tests/test_pi_extension_contract.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""最小 Pi Extension 只声明 QA Core 白名单工具。"""

from __future__ import annotations

import unittest
from pathlib import Path


class PiExtensionContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.extension = (
            Path(__file__).resolve().parents[1] / "pi" / "extensions" / "qa-core-tools.ts"
        )

    def test_extension_registers_only_the_read_only_tool_contract(self) -> None:
        content = self.extension.read_text(encoding="utf-8")
        for tool_name in (
            "query_metric",
            "query_finance_metric",
            "query_crm_metric",
            "search_authorized_knowledge",
            "get_product",
            "get_product_performance",
            "get_order_snapshot",
            "get_expense_snapshot",
            "get_lead_snapshot",
            "get_refund_snapshot",
        ):
            self.assertIn(f'"{tool_name}"', content)
        self.assertEqual(content.count("pi.registerTool("), 10)
        self.assertIn('pi.registerCommand("qa-core-tools"', content)
        self.assertIn('pi.registerCommand("qa-core-tool-probe"', content)

    def test_extension_does_not_enable_builtin_or_process_capabilities(self) -> None:
        content = self.extension.read_text(encoding="utf-8")
        for forbidden in (
            "createBashTool",
            "createReadTool",
            "createWriteTool",
            "fetch(",
            "spawn(",
        ):
            self.assertNotIn(forbidden, content)
        self.assertIn("callToolBridge", content)
        self.assertNotIn("TOOL_BACKEND_NOT_ATTACHED", content)


if __name__ == "__main__":
    unittest.main()
