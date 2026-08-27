"""实际 Pi Extension 到本机 Tool Bridge 的模型无关探针回归。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.commerce import CommerceStore
from app.pi_rpc_gateway import PiRpcGateway, PiRpcGatewayError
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

    def test_probe_requires_the_read_only_registry(self) -> None:
        with self.assertRaisesRegex(PiRpcGatewayError, "PI_TOOL_BRIDGE_NOT_CONFIGURED"):
            PiRpcGateway().probe_tool_bridge()


if __name__ == "__main__":
    unittest.main()
