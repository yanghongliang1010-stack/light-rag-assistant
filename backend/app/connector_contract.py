# =============================================================================
# QA Core 模块说明：backend/app/connector_contract.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Mock 与未来真实业务 Connector 共用的只读合同边界。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping, Protocol, TypeVar

T = TypeVar("T")


class ConnectorContractError(ValueError):
    """Connector 声明、能力或公开输出不满足受控合同。"""


@dataclass(frozen=True)
class ConnectorContract:
    """不含地址、密钥、业务正文的 Connector 能力与输出合同。"""

    connector_key: str
    connector_version: str
    adapter_mode: str  # mock_public_synthetic | future_real
    source_system: str
    evidence_contract_version: str
    capabilities: frozenset[str]
    required_output_fields: Mapping[str, frozenset[str]]
    read_only: bool = True

    def validate_capability(self, capability: str) -> None:
        if not self.read_only or capability not in self.capabilities:
            raise ConnectorContractError("CONNECTOR_CAPABILITY_FORBIDDEN")

    def validate_public_output(
        self,
        capability: str,
        *,
        success: bool,
        data: Mapping[str, object] | None,
    ) -> str | None:
        """只验证成功输出的字段形状；失败仍由既有稳定原因码表达。"""
        self.validate_capability(capability)
        if not success:
            return None
        if not isinstance(data, Mapping):
            return "CONNECTOR_OUTPUT_SCHEMA_INVALID"
        required = self.required_output_fields.get(capability)
        if required is None or not required.issubset(data):
            return "CONNECTOR_OUTPUT_SCHEMA_INVALID"
        return None

    def public_metadata(self, capability: str) -> dict[str, object]:
        self.validate_capability(capability)
        return {
            "connector_key": self.connector_key,
            "connector_version": self.connector_version,
            "adapter_mode": self.adapter_mode,
            "source_system": self.source_system,
            "evidence_contract_version": self.evidence_contract_version,
            "read_only": self.read_only,
        }


class ConnectorAdapter(Protocol):
    """未来真实 Connector 必须维持与 Mock 相同的能力与字段合同。"""

    contract: ConnectorContract

    def bind(self, capability: str, handler: Callable[[T], object]) -> Callable[[T], object]: ...


@dataclass(frozen=True)
class MockConnectorAdapter:
    """公开合成业务适配器：只绑定声明能力，不持有网络地址或真实凭证。"""

    contract: ConnectorContract

    def bind(self, capability: str, handler: Callable[[T], object]) -> Callable[[T], object]:
        self.contract.validate_capability(capability)
        return handler


_TOOL_NAMES = frozenset(
    {
        "query_metric",
        "query_finance_metric",
        "query_crm_metric",
        "search_authorized_knowledge",
        "get_product",
        "list_inventory",
        "get_product_performance",
        "get_order_snapshot",
        "get_expense_snapshot",
        "get_lead_snapshot",
        "get_refund_snapshot",
    }
)

PUBLIC_SYNTHETIC_MOCK_CONTRACT = ConnectorContract(
    connector_key="public-synthetic-mock",
    connector_version="v1",
    adapter_mode="mock_public_synthetic",
    source_system="public-synthetic",
    evidence_contract_version="public-synthetic-connector-v1",
    capabilities=_TOOL_NAMES,
    required_output_fields={
        "query_metric": frozenset(
            {"answer", "metric", "business_dates", "data_version_key", "source_system"}
        ),
        "query_finance_metric": frozenset(
            {"answer", "metric", "business_dates", "data_version_key", "source_system"}
        ),
        "query_crm_metric": frozenset(
            {"answer", "metric", "business_dates", "data_version_key", "source_system"}
        ),
        "search_authorized_knowledge": frozenset(
            {"answer", "sources", "knowledge_base_version_key", "retrieval_contract_version"}
        ),
        "get_product": frozenset({"product_id", "name", "price", "stock", "status"}),
        "list_inventory": frozenset({"items", "data_version_key", "source_system"}),
        "get_product_performance": frozenset(
            {
                "product_id",
                "business_date_start",
                "business_date_end",
                "paid_sales_quantity",
                "paid_sales_amount",
                "impressions",
                "product_page_visits",
                "add_to_cart_count",
                "paid_order_count",
                "gross_profit_amount",
                "currency",
                "data_version_key",
                "source_system",
            }
        ),
        "get_order_snapshot": frozenset(
            {"order_id", "product_id", "product_name", "amount", "status", "logistics"}
        ),
        "get_expense_snapshot": frozenset(
            {"kind_label", "fields", "data_version_key", "source_system"}
        ),
        "get_lead_snapshot": frozenset(
            {"kind_label", "fields", "data_version_key", "source_system"}
        ),
        "get_refund_snapshot": frozenset(
            {"kind_label", "fields", "data_version_key", "source_system"}
        ),
    },
)


def public_synthetic_mock_adapter() -> MockConnectorAdapter:
    return MockConnectorAdapter(PUBLIC_SYNTHETIC_MOCK_CONTRACT)
