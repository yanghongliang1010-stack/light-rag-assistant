# =============================================================================
# QA Core 模块说明：backend/tests/test_pi_tool_probe.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""实际 Pi Extension 到本机 Tool Bridge 的模型无关探针回归。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.commerce import CommerceStore
from app.pi_rpc_gateway import PiRpcGateway, PiRpcGatewayError
from app.routing import Intent
from app.tool_registry import create_read_only_tool_registry


class PiToolProbeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        (root / "products.json").write_text(
            '[{"product_id":"P1001","name":"公开商品","price":9.9,"stock":8,'
            '"status":"In Stock","description":"not exposed"}]',
            encoding="utf-8",
        )
        (root / "orders.json").write_text("[]", encoding="utf-8")
        self.registry = create_read_only_tool_registry(
            commerce=CommerceStore(root), structured_metrics=None, authorized_rag=None
        )

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_actual_pi_extension_executes_fixed_public_tool_probe(self) -> None:
        gateway = PiRpcGateway(tool_registry=self.registry)
        try:
            result = gateway.probe_tool_bridge()
        finally:
            gateway.close()
        self.assertTrue(result["success"])
        self.assertEqual(result["tool_name"], "get_product")
        self.assertEqual(result["data"]["product_id"], "P1001")
        self.assertNotIn("description", result["data"])

    def test_probe_policy_is_limited_to_the_registered_product_agent(self) -> None:
        gateway = PiRpcGateway(tool_registry=self.registry)
        try:
            policy = gateway._policy_resolver.resolve_for_intent(Intent.PRODUCT_QUERY)
        finally:
            gateway.close()
        self.assertEqual(policy.agent_key, "product-evidence")
        self.assertEqual(policy.allowed_tool_names, frozenset({"get_product"}))

    def test_probe_requires_the_read_only_registry(self) -> None:
        with self.assertRaisesRegex(PiRpcGatewayError, "PI_TOOL_BRIDGE_NOT_CONFIGURED"):
            PiRpcGateway().probe_tool_bridge()


if __name__ == "__main__":
    unittest.main()
