# =============================================================================
# QA Core 模块说明：backend/tests/test_pi_deepseek_setup_script.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""DeepSeek 本机配置脚本的秘密保护合同。"""

from __future__ import annotations

import unittest
from pathlib import Path


class PiDeepSeekSetupScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(__file__).resolve().parents[1]
        self.script = (root / "scripts" / "configure_pi_deepseek_key.sh").read_text(
            encoding="utf-8"
        )

    def test_reads_key_without_echoing_or_committing_it(self) -> None:
        self.assertIn("read -r -s deepseek_key", self.script)
        self.assertIn("unset deepseek_key", self.script)
        self.assertNotIn("echo $deepseek_key", self.script)
        self.assertNotIn('echo "$deepseek_key"', self.script)
        self.assertNotIn("git ", self.script)

    def test_writes_only_the_required_configuration_with_private_permissions(self) -> None:
        for setting in (
            "QA_CORE_EXTERNAL_AI_ENABLED=true",
            "QA_CORE_PI_EXTERNAL_MODEL_ENABLED=true",
            "QA_CORE_PI_MODEL_PROVIDER=deepseek",
            "QA_CORE_PI_MODEL_ID=deepseek-v4-flash",
            "DEEPSEEK_API_KEY=$deepseek_key",
        ):
            self.assertIn(setting, self.script)
        self.assertIn('chmod 600 "$temp_file"', self.script)


if __name__ == "__main__":
    unittest.main()
