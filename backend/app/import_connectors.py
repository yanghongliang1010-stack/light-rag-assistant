# =============================================================================
# QA Core 模块说明：backend/app/import_connectors.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""受控的数据导入能力目录。

这里仅描述可由人工导出 CSV 后导入的常用来源，以及未来接入前必须完成的
授权配置。它不保存 Token、OAuth 地址或第三方 API 配置，也不会发起网络请求。
"""

from __future__ import annotations

from typing import Final

MANUAL_RETAIL_SCHEMA_VERSION: Final = "qa-core-retail-detail-v1"
MANUAL_INVENTORY_SCHEMA_VERSION: Final = "qa-core-inventory-snapshot-v1"

CONNECTION_SYNC_MODES: Final = (
    {
        "key": "manual_export_csv",
        "display_name": "导出 CSV 后手动上传",
        "availability": "available",
    },
    {
        "key": "api_poll",
        "display_name": "定时 API 拉取",
        "availability": "authorization_required",
    },
    {
        "key": "webhook",
        "display_name": "事件推送",
        "availability": "authorization_required",
    },
)

CONNECTION_SCHEDULES: Final = (
    {"key": "manual", "display_name": "按需导入"},
    {"key": "daily", "display_name": "每日一次"},
    {"key": "hourly", "display_name": "每小时一次（直连启用后）"},
)

_AUTH_METHODS_BY_CATEGORY: Final = {
    "协同与表格": (
        {"key": "oauth2", "display_name": "OAuth 2.0 授权"},
        {"key": "app_credential", "display_name": "应用凭据授权"},
    ),
    "CRM": (
        {"key": "oauth2", "display_name": "OAuth 2.0 授权"},
        {"key": "api_credential", "display_name": "API 凭据授权"},
    ),
    "ERP": (
        {"key": "oauth2", "display_name": "OAuth 2.0 授权"},
        {"key": "api_credential", "display_name": "应用凭据授权"},
    ),
    "电商": (
        {"key": "oauth2", "display_name": "店铺 OAuth 授权"},
        {"key": "api_credential", "display_name": "服务商应用授权"},
    ),
}


_MANUAL_UPLOAD_PROFILES: Final = (
    {
        "key": "retail_sales_detail",
        "display_name": "销量明细",
        "description": "上传商品主表与订单明细；适用于按上传批次更新的销量和销售额。",
        "entity_kinds": ["PRODUCT_MASTER", "ORDER_DETAIL"],
        "schema_version": MANUAL_RETAIL_SCHEMA_VERSION,
        "default_source_system": "manual_retail_csv",
        "recommended_batch_type": "DAILY_PARTITION_SNAPSHOT",
        "availability": "available",
    },
    {
        "key": "inventory_snapshot",
        "display_name": "库存快照",
        "description": "上传一个时点的商品可用、锁定和在途库存；不是平台实时推送。",
        "entity_kinds": ["INVENTORY_SNAPSHOT"],
        "schema_version": MANUAL_INVENTORY_SCHEMA_VERSION,
        "default_source_system": "manual_inventory_csv",
        "recommended_batch_type": "DAILY_PARTITION_SNAPSHOT",
        "availability": "available",
    },
)


_CONNECTORS: Final = (
    {
        "key": "feishu_bitable",
        "display_name": "飞书多维表格",
        "category": "协同与表格",
        "source_system": "feishu_bitable",
    },
    {
        "key": "dingtalk_sheet",
        "display_name": "钉钉表格",
        "category": "协同与表格",
        "source_system": "dingtalk_sheet",
    },
    {
        "key": "wecom_sheet",
        "display_name": "企业微信表格",
        "category": "协同与表格",
        "source_system": "wecom_sheet",
    },
    {
        "key": "salesforce",
        "display_name": "Salesforce",
        "category": "CRM",
        "source_system": "salesforce",
    },
    {
        "key": "hubspot",
        "display_name": "HubSpot",
        "category": "CRM",
        "source_system": "hubspot",
    },
    {
        "key": "zoho_crm",
        "display_name": "Zoho CRM",
        "category": "CRM",
        "source_system": "zoho_crm",
    },
    {
        "key": "xiaoshouyi",
        "display_name": "销售易",
        "category": "CRM",
        "source_system": "xiaoshouyi",
    },
    {
        "key": "fenxiangxiaoke",
        "display_name": "纷享销客",
        "category": "CRM",
        "source_system": "fenxiangxiaoke",
    },
    {
        "key": "kingdee",
        "display_name": "金蝶云",
        "category": "ERP",
        "source_system": "kingdee",
    },
    {
        "key": "yonyou",
        "display_name": "用友",
        "category": "ERP",
        "source_system": "yonyou",
    },
    {
        "key": "shopify",
        "display_name": "Shopify",
        "category": "电商",
        "source_system": "shopify",
    },
    {
        "key": "youzan",
        "display_name": "有赞",
        "category": "电商",
        "source_system": "youzan",
    },
    {
        "key": "douyin_shop",
        "display_name": "抖店",
        "category": "电商",
        "source_system": "douyin_shop",
    },
    {
        "key": "taobao_shop",
        "display_name": "淘宝/天猫",
        "category": "电商",
        "source_system": "taobao_shop",
    },
)


def import_capabilities() -> dict[str, object]:
    """返回只含显示元数据的目录，不含密钥、地址、字段值或真实连接状态。"""
    return {
        "catalog_version": "import-capabilities-v1",
        "manual_upload_profiles": [dict(profile) for profile in _MANUAL_UPLOAD_PROFILES],
        "connectors": [
            {
                **connector,
                "availability": "authorization_required",
                "transport": "可先导出 CSV 手动上传；直连需另行授权",
                "supported_upload_profiles": [
                    "retail_sales_detail",
                    "inventory_snapshot",
                ],
                "auth_methods": [
                    dict(method) for method in _AUTH_METHODS_BY_CATEGORY[connector["category"]]
                ],
                "sync_modes": [dict(mode) for mode in CONNECTION_SYNC_MODES],
                "schedules": [dict(schedule) for schedule in CONNECTION_SCHEDULES],
                "resource_reference_hint": "填写非敏感的表格、对象、报表或资源名称/ID；不要填写访问凭据、密码、Cookie 或 API Key。",
            }
            for connector in _CONNECTORS
        ],
    }


def connector_definition(connector_key: str) -> dict[str, object] | None:
    """按稳定键解析一个目录项，仅供本地连接草稿校验使用。"""
    from app.external_providers import DEMO_CONNECTOR, DEMO_CONNECTOR_KEY

    if connector_key == DEMO_CONNECTOR_KEY:
        return dict(DEMO_CONNECTOR)
    for connector in _CONNECTORS:
        if connector["key"] == connector_key:
            return {
                **connector,
                "auth_methods": [
                    dict(method) for method in _AUTH_METHODS_BY_CATEGORY[connector["category"]]
                ],
                "sync_modes": [dict(mode) for mode in CONNECTION_SYNC_MODES],
                "schedules": [dict(schedule) for schedule in CONNECTION_SCHEDULES],
            }
    return None


def manual_upload_profile(profile_key: str) -> dict[str, object] | None:
    """按稳定键解析上传资料类型，避免连接草稿接收未知领域。"""
    if profile_key == "product_catalog":
        return {
            "key": "product_catalog",
            "schema_version": "qa-core-product-catalog-v1",
            "entity_kinds": ["PRODUCT_MASTER"],
        }
    for profile in _MANUAL_UPLOAD_PROFILES:
        if profile["key"] == profile_key:
            return dict(profile)
    return None
