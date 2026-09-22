# =============================================================================
# QA Core 模块说明：backend/tests/test_project_documentation.py
# 模块职责：验证公开维护文档保留当前验证范围与证据边界。
# 主要流程：读取验证记录，确认自动化覆盖和未验证范围可被核对。
# 使用边界：只校验仓库内公开说明，不读取私有运行数据。
# =============================================================================
"""当前项目验证文档的最低完整性回归。"""

from __future__ import annotations

import unittest
from pathlib import Path


VALIDATION = Path(__file__).resolve().parents[2] / "docs/VALIDATION.md"


class ProjectDocumentationTests(unittest.TestCase):
    def test_validation_document_maps_core_test_domains(self) -> None:
        content = VALIDATION.read_text(encoding="utf-8")

        for required in ("指标公式", "路由", "导入校验", "权限", "正常路径", "拒绝/边界路径"):
            self.assertIn(required, content)
        for test_file in (
            "test_structured_metrics.py",
            "test_routing.py",
            "test_import_admission.py",
            "test_auth_bootstrap.py",
        ):
            self.assertIn(test_file, content)

    def test_validation_document_keeps_evidence_boundary_explicit(self) -> None:
        content = VALIDATION.read_text(encoding="utf-8")

        self.assertIn("不读取 Pilot 私有数据", content)
        self.assertIn("不调用外部模型", content)
        self.assertIn("不证明 PostgreSQL", content)
        self.assertIn("不把替身测试表述为集成或端到端验证", content)
