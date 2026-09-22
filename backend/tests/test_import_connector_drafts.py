# =============================================================================
# QA Core 模块说明：backend/tests/test_import_connector_drafts.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""连接草稿只保存非敏感接入计划，不建立任何第三方连接。"""

from __future__ import annotations

import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from app import (
    execution_records,  # noqa: F401 - register shared execution FK before metadata.create_all
)
from app.auth_bootstrap import app_user, metadata
from app.import_connector_drafts import (
    ImportConnectorDraftError,
    ImportConnectorDraftInput,
    ImportConnectorDraftService,
)
from sqlalchemy import create_engine

SYNTHETIC_USER_ID = "00000000-0000-4000-8000-000000000001"


class ImportConnectorDraftTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.engine = create_engine(f"sqlite:///{Path(self.temp_dir.name) / 'drafts.sqlite3'}")
        metadata.create_all(self.engine)
        self.now = datetime(2026, 9, 21, tzinfo=UTC)
        with self.engine.begin() as connection:
            connection.execute(
                app_user.insert().values(
                    user_id=SYNTHETIC_USER_ID,
                    login_name="synthetic.owner",
                    password_hash="synthetic-hash",
                    account_state="active",
                    failed_login_count=0,
                    locked_until=None,
                    created_at=self.now,
                    disabled_at=None,
                )
            )
        self.service = ImportConnectorDraftService(self.engine)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    @staticmethod
    def _draft(**overrides: str) -> ImportConnectorDraftInput:
        values = {
            "connector_key": "feishu_bitable",
            "connection_name": "华东库存日报",
            "upload_profile_key": "inventory_snapshot",
            "sync_mode": "manual_export_csv",
            "authorization_method": "oauth2",
            "resource_reference": "warehouse_inventory_table",
            "authorization_scope_ref": "operations-local-use-v2",
            "schedule_key": "daily",
        }
        values.update(overrides)
        return ImportConnectorDraftInput(**values)

    def test_create_and_list_return_only_safe_draft_summary(self) -> None:
        summary = self.service.create(
            user_id=SYNTHETIC_USER_ID,
            draft=self._draft(),
            now=self.now,
        )

        self.assertEqual(summary.connection_state, "manual_export_ready")
        self.assertEqual(summary.connector_key, "feishu_bitable")
        listed = self.service.list_for_user(user_id=SYNTHETIC_USER_ID)
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0].connector_draft_id, summary.connector_draft_id)
        self.assertEqual(listed[0].connection_state, summary.connection_state)
        self.assertEqual(listed[0].created_at.replace(tzinfo=UTC), summary.created_at)
        self.assertNotIn("resource_reference", listed[0].__dict__)
        self.assertNotIn("authorization_scope_ref", listed[0].__dict__)

    def test_rejects_unknown_catalog_values_and_secret_like_resource_reference(self) -> None:
        for invalid in (
            self._draft(connector_key="unknown"),
            self._draft(sync_mode="unknown"),
            self._draft(authorization_method="unknown"),
            self._draft(resource_reference="token-value"),
            self._draft(connection_name="   "),
            self._draft(authorization_scope_ref="   "),
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ImportConnectorDraftError):
                    self.service.create(
                        user_id=SYNTHETIC_USER_ID,
                        draft=invalid,
                        now=self.now,
                    )


if __name__ == "__main__":
    unittest.main()
