"""公开合成 Pi 模型探针的 Node 侧隔离合同。"""

from __future__ import annotations

import unittest
from pathlib import Path


class PiModelProbeSidecarContractTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(__file__).resolve().parents[1]
        self.script = (root / "pi-runtime" / "scripts" / "rpc-model-probe-gateway.mjs").read_text(
            encoding="utf-8"
        )

    def test_sidecar_accepts_only_fixed_public_probe_and_disables_tools(self) -> None:
        self.assertIn('request.type !== "public_synthetic_model_probe"', self.script)
        self.assertIn('const EXPECTED_REPLY = "QA_CORE_PI_PUBLIC_SYNTHETIC_OK"', self.script)
        self.assertIn('"--no-tools"', self.script)
        self.assertIn('"--thinking"', self.script)
        self.assertIn('"off"', self.script)
        self.assertNotIn("QA_CORE_PI_TOOL_BRIDGE_SOCKET", self.script)
        self.assertNotIn("get_product", self.script)

    def test_sidecar_does_not_accept_a_caller_supplied_prompt(self) -> None:
        self.assertIn(
            'Object.keys(request).some((key) => key !== "id" && key !== "type")', self.script
        )
        self.assertIn("message: FIXED_PROMPT", self.script)
        self.assertNotIn("request.message", self.script)


if __name__ == "__main__":
    unittest.main()
