# =============================================================================
# QA Core 模块说明：backend/tests/test_pi_model_probe_runner_contract.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""公开合成 Pi 模型探针执行入口的静态合同。"""

from __future__ import annotations

import unittest
from pathlib import Path


class PiModelProbeRunnerContractTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(__file__).resolve().parents[1]
        self.script = (root / "scripts" / "run_pi_synthetic_model_probe.py").read_text(
            encoding="utf-8"
        )

    def test_runner_reuses_environment_gate_and_never_touches_the_secret(self) -> None:
        self.assertIn("pi_external_model_config_from_environment", self.script)
        self.assertNotIn("DEEPSEEK_API_KEY", self.script)
        self.assertNotIn("os.getenv", self.script)
        self.assertNotIn("os.environ", self.script)

    def test_runner_output_is_safe_aggregate_summary_only(self) -> None:
        self.assertIn("responseConfirmed", self.script)
        self.assertIn("toolCallCount", self.script)
        self.assertIn("error_code", self.script)
        # 探针正文和提示词由 app/pi_rpc_gateway 内部解析，入口不接触原文。
        self.assertNotIn("assistantText", self.script)
        self.assertNotIn("FIXED_PROMPT", self.script)
        self.assertNotIn("stdout", self.script)


if __name__ == "__main__":
    unittest.main()
