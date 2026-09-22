# =============================================================================
# QA Core 模块说明：backend/tests/test_stage9_unit_coverage.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""阶段 9 第一项测试覆盖清单的最低完整性回归。"""

from __future__ import annotations

import unittest
from pathlib import Path

COVERAGE = Path(__file__).resolve().parents[2] / "docs/project/STAGE9_UNIT_COVERAGE.md"


class Stage9UnitCoverageTests(unittest.TestCase):
    def test_coverage_record_maps_all_required_domains_to_normal_and_boundary_tests(self) -> None:
        content = COVERAGE.read_text(encoding="utf-8")

        for required in ("指标公式", "路由", "导入校验", "权限", "正常路径", "拒绝/边界路径"):
            self.assertIn(required, content)
        for test_file in (
            "test_structured_metrics.py",
            "test_routing.py",
            "test_import_admission.py",
            "test_auth_bootstrap.py",
        ):
            self.assertIn(test_file, content)

    def test_coverage_record_keeps_the_integration_and_browser_boundary_explicit(self) -> None:
        content = COVERAGE.read_text(encoding="utf-8")

        self.assertIn("不证明 PostgreSQL", content)
        self.assertIn("不把替身测试表述为集成或端到端验证", content)
