"""外部只读适配器接口；真实平台无适配器时明确拒绝，绝不回退演示。"""

import csv
import json
import os
from io import StringIO
from pathlib import Path
from typing import Protocol

from app.catalog_csv import CatalogError, parse_catalog_csv

DEMO_CONNECTOR_KEY = "synthetic_external_api"
DEMO_CONNECTOR = {
    "key": DEMO_CONNECTOR_KEY,
    "display_name": "演示外部 API",
    "category": "演示",
    "source_system": "synthetic_external",
    "availability": "available",
    "transport": "本机模拟 API · 演示数据",
    "supported_upload_profiles": ["product_catalog"],
    "auth_methods": [{"key": "public_fixture", "display_name": "公开合成数据，无需凭据"}],
    "sync_modes": [{"key": "api_poll", "display_name": "API 拉取", "availability": "available"}],
    "schedules": [{"key": "manual", "display_name": "按需同步"}],
    "resource_reference_hint": "catalog-v1 或 catalog-v2；切换版本可演示商品更新。",
}


def demo_enabled():
    return (
        os.getenv("QA_CORE_MOCK_SYSTEM_ENABLED", "false").lower() == "true"
        or os.getenv("QA_CORE_TESTING", "false").lower() == "true"
    )


class ExternalCatalogProvider(Protocol):
    def read(self, resource_reference: str) -> tuple[bytes, str]: ...


class SyntheticExternalProvider:
    def read(self, resource_reference):
        if not demo_enabled():
            raise CatalogError("当前环境未启用演示数据源。", 503)
        rows = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "data/examples/external_catalog_public_synthetic.json"
            ).read_text()
        )
        if resource_reference not in rows:
            raise CatalogError("演示资源不存在，请填写 catalog-v1 或 catalog-v2。")
        snapshot = rows[resource_reference]
        buffer = StringIO()
        fields = [
            "product_id",
            "product_name",
            "category_name",
            "listed_price",
            "product_status",
            "department_name",
        ]
        writer = csv.DictWriter(buffer, fieldnames=fields)
        writer.writeheader()
        writer.writerows(snapshot["products"])
        payload = buffer.getvalue().encode()
        parse_catalog_csv(payload)
        return payload, snapshot["version"]


def provider_for(key):
    if key == DEMO_CONNECTOR_KEY:
        return SyntheticExternalProvider()
    # 在此注册获准启用的真实平台适配器；未配置时不读取、不假装连通。
    raise CatalogError("该平台的 API 适配器与授权尚未配置，不能测试或同步。", 503)
