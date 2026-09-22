# =============================================================================
# QA Core 模块说明：backend/tests/test_reliability_drill_record.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""阶段 8 故障演练记录的最低完整性回归。"""

from __future__ import annotations

import unittest
from pathlib import Path

RECORD = Path(__file__).resolve().parents[2] / "docs/project/RELIABILITY_DRILL_RECORD.md"


class ReliabilityDrillRecordTests(unittest.TestCase):
    def test_record_contains_each_synthetic_drill_and_required_review_fields(self) -> None:
        content = RECORD.read_text(encoding="utf-8")

        for scenario in ("D-REDIS-001", "D-WORKER-001", "D-MODEL-001", "D-FILE-001", "D-DISK-001"):
            self.assertIn(scenario, content)
        for required_section in (
            "相对时间",
            "影响结论",
            "恢复动作",
            "改进项与进入 Pilot 前门槛",
            "Gate 2",
        ):
            self.assertIn(required_section, content)

    def test_record_does_not_misrepresent_synthetic_evidence_as_a_real_incident(self) -> None:
        content = RECORD.read_text(encoding="utf-8")

        self.assertIn("不是系统真实时间", content)
        self.assertIn("未连接真实 PostgreSQL/Redis", content)
        self.assertIn("未发送 macOS 通知", content)
