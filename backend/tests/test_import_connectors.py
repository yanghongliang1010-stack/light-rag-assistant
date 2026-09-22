# =============================================================================
# QA Core 模块说明：backend/tests/test_import_connectors.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""导入入口目录只描述可选来源，绝不隐式接入真实第三方系统。"""

from __future__ import annotations

import unittest

from app.import_connectors import (
    MANUAL_INVENTORY_SCHEMA_VERSION,
    MANUAL_RETAIL_SCHEMA_VERSION,
    import_capabilities,
)


class ImportConnectorCatalogTests(unittest.TestCase):
    def test_catalog_exposes_manual_sales_inventory_and_common_reserved_sources(self) -> None:
        catalog = import_capabilities()

        profiles = {item["key"]: item for item in catalog["manual_upload_profiles"]}
        self.assertEqual(
            profiles["retail_sales_detail"]["schema_version"], MANUAL_RETAIL_SCHEMA_VERSION
        )
        self.assertEqual(
            profiles["inventory_snapshot"]["schema_version"], MANUAL_INVENTORY_SCHEMA_VERSION
        )
        self.assertEqual(profiles["inventory_snapshot"]["entity_kinds"], ["INVENTORY_SNAPSHOT"])

        connector_keys = {item["key"] for item in catalog["connectors"]}
        self.assertTrue(
            {
                "feishu_bitable",
                "salesforce",
                "hubspot",
                "kingdee",
                "shopify",
                "douyin_shop",
            }
            <= connector_keys
        )
        self.assertTrue(
            all(item["availability"] == "authorization_required" for item in catalog["connectors"])
        )
        feishu = next(item for item in catalog["connectors"] if item["key"] == "feishu_bitable")
        self.assertEqual(
            [item["key"] for item in feishu["sync_modes"]],
            ["manual_export_csv", "api_poll", "webhook"],
        )
        self.assertEqual(feishu["sync_modes"][0]["availability"], "available")
        self.assertTrue(feishu["auth_methods"])
        self.assertTrue(feishu["schedules"])

    def test_catalog_contains_no_network_credentials_or_external_endpoint(self) -> None:
        catalog = import_capabilities()

        self.assertNotIn("http", str(catalog).lower())
        self.assertNotIn("access_token", str(catalog).lower())
        self.assertNotIn("client_secret", str(catalog).lower())


if __name__ == "__main__":
    unittest.main()
