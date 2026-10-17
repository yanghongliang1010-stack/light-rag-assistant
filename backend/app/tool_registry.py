# =============================================================================
# QA Core 模块说明：backend/app/tool_registry.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Pi 与 QA Core 共用的只读业务工具注册表。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any, Callable, FrozenSet, Mapping

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.authorized_rag import AuthorizedRagError, AuthorizedRagResult
from app.commerce import CommerceStore
from app.connector_contract import (
    ConnectorContract,
    ConnectorContractError,
    public_synthetic_mock_adapter,
)
from app.connector_reliability import ConnectorCallError, ConnectorCallGuard
from app.observability import log_event

if TYPE_CHECKING:
    from app.domain_snapshots import DomainSnapshotService
    from app.product_performance import ProductPerformanceSnapshotService
from app.structured_metrics import (
    ControlledMetricQueryService,
    MetricName,
    MetricQueryPlan,
    StructuredMetricError,
    render_metric_query_result,
)

_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$"


class ToolInput(BaseModel):
    """所有工具参数拒绝额外字段，避免把自由文本转换为执行能力。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class MetricToolInput(ToolInput):
    metric: MetricName
    # 阶段 14：指标日期范围放宽到 31 天，支持近 N 天趋势工具调用。
    business_dates: tuple[date, ...] = Field(min_length=1, max_length=31)


class AuthorizedKnowledgeToolInput(ToolInput):
    question: str = Field(min_length=1, max_length=1_000)


class ProductToolInput(ToolInput):
    product_id: str = Field(pattern=_ID_PATTERN)


class InventoryListToolInput(ToolInput):
    """库存清单不接收自由筛选，固定返回最多 20 个有库存商品。"""

    limit: int = Field(default=20, ge=1, le=20)


class ProductPerformanceToolInput(ToolInput):
    """商品经营快照只接受稳定商品编号，不接受自由筛选或 SQL。"""

    product_id: str = Field(pattern=_ID_PATTERN)


class OrderSnapshotToolInput(ToolInput):
    order_id: str = Field(pattern=_ID_PATTERN)


# 阶段 14：多业务域受控单据快照输入（编号模式与记忆层一致）。
class ExpenseSnapshotToolInput(ToolInput):
    expense_id: str = Field(pattern=_ID_PATTERN)


class LeadSnapshotToolInput(ToolInput):
    lead_id: str = Field(pattern=_ID_PATTERN)


class RefundSnapshotToolInput(ToolInput):
    refund_id: str = Field(pattern=_ID_PATTERN)


@dataclass(frozen=True)
class ToolAccessContext:
    """工具调用者的最小权限上下文。

    ``actor_role`` 表示已登录用户的授权；Agent 策略是独立的第二道门。所有
    Agent/Pi 路径必须设置 ``require_agent_policy``，普通服务层单元测试仍可
    用只读负责人上下文验证工具自身的参数/结果合同。
    """

    actor_role: str
    read_only: bool = True
    agent_key: str | None = None
    allowed_tool_names: FrozenSet[str] | None = None
    policy_ref: str | None = None
    require_agent_policy: bool = False


@dataclass(frozen=True)
class ToolResult:
    """工具的公开结果与进程内受控证据。

    ``data`` 是可跨 Pi Unix Socket 返回的白名单字段。``internal_artifact``
    只供同一受控 Python 进程中的固定图复用，绝不能经由桥接序列化；这样固定
    图可以真正走 ToolRegistry，同时不必从展示文本反向解析证据对象。
    """

    success: bool
    tool_name: str
    data: dict[str, object] | None = None
    error_code: str | None = None
    internal_artifact: object | None = field(default=None, repr=False, compare=False)

    def public_payload(self) -> dict[str, object | None]:
        """返回可发送到进程外的字段，永不包含内部证据对象。"""
        return {
            "success": self.success,
            "tool_name": self.tool_name,
            "data": self.data,
            "error_code": self.error_code,
        }


ToolHandler = Callable[[ToolInput], ToolResult]


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    input_model: type[ToolInput]
    handler: ToolHandler
    required_role: str = "owner"
    read_only: bool = True
    connector_contract: ConnectorContract | None = None

    def public_contract(self) -> dict[str, object]:
        """给后续 Pi Extension 使用的固定工具描述，不包含处理器实现。"""
        contract = {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_model.model_json_schema(),
            "required_role": self.required_role,
            "read_only": self.read_only,
        }
        if self.connector_contract is not None:
            contract["connector"] = self.connector_contract.public_metadata(self.name)
        return contract


class ToolRegistry:
    """集中处理工具注册、白名单、权限、参数校验、执行和安全日志。"""

    def __init__(
        self, *, connector_call_guard: ConnectorCallGuard[ToolResult] | None = None
    ) -> None:
        self._definitions: dict[str, ToolDefinition] = {}
        self._connector_call_guard = connector_call_guard or ConnectorCallGuard()

    def register(self, definition: ToolDefinition) -> None:
        if not definition.name or definition.name in self._definitions:
            raise ValueError("TOOL_REGISTRATION_INVALID")
        if not definition.read_only:
            raise ValueError("TOOL_WRITE_OPERATION_FORBIDDEN")
        if definition.connector_contract is not None:
            try:
                definition.connector_contract.validate_capability(definition.name)
            except ConnectorContractError as error:
                raise ValueError("TOOL_CONNECTOR_CONTRACT_INVALID") from error
        self._definitions[definition.name] = definition

    def get(self, name: str) -> ToolDefinition | None:
        return self._definitions.get(name)

    def list_contracts(self) -> list[dict[str, object]]:
        return [self._definitions[name].public_contract() for name in sorted(self._definitions)]

    def execute(
        self,
        name: str,
        arguments: Mapping[str, object],
        *,
        context: ToolAccessContext,
    ) -> ToolResult:
        definition = self.get(name)
        if definition is None:
            return self._failure(name, "TOOL_NOT_FOUND", context=context)
        if not context.read_only or context.actor_role != definition.required_role:
            return self._failure(name, "TOOL_ACCESS_DENIED", context=context)
        if context.require_agent_policy:
            if (
                not context.agent_key
                or not context.policy_ref
                or context.allowed_tool_names is None
            ):
                return self._failure(name, "TOOL_POLICY_REQUIRED", context=context)
            if name not in context.allowed_tool_names:
                return self._failure(name, "TOOL_POLICY_DENIED", context=context)
        try:
            parsed = definition.input_model.model_validate(dict(arguments))
        except ValidationError:
            return self._failure(name, "TOOL_ARGUMENT_INVALID", context=context)
        try:
            if definition.connector_contract is None:
                result = definition.handler(parsed)
            else:
                result = self._connector_call_guard.call(
                    contract=definition.connector_contract,
                    capability=name,
                    handler=lambda: definition.handler(parsed),
                    is_transient_failure=_is_transient_tool_failure,
                )
        except ConnectorCallError as error:
            return self._failure(name, str(error), context=context)
        except Exception:
            return self._failure(name, "TOOL_EXECUTION_UNAVAILABLE", context=context)
        if definition.connector_contract is not None:
            try:
                connector_error = definition.connector_contract.validate_public_output(
                    name,
                    success=result.success,
                    data=result.data,
                )
            except ConnectorContractError:
                return self._failure(name, "TOOL_CONNECTOR_CONTRACT_INVALID", context=context)
            if connector_error is not None:
                return self._failure(name, connector_error, context=context)
        self._log_result(result, context=context)
        return result

    def connector_health(self) -> list[dict[str, object]]:
        """供后续安全 Dashboard 使用的只读 Connector 治理摘要。"""
        return self._connector_call_guard.snapshot()

    def _failure(
        self, name: str, error_code: str, *, context: ToolAccessContext | None = None
    ) -> ToolResult:
        result = ToolResult(success=False, tool_name=name, error_code=error_code)
        self._log_result(result, context=context)
        return result

    @staticmethod
    def _log_result(result: ToolResult, *, context: ToolAccessContext | None = None) -> None:
        metadata: dict[str, object] = {}
        if context is not None and context.agent_key:
            metadata["agent_key"] = context.agent_key
        if context is not None and context.policy_ref:
            metadata["policy_ref"] = context.policy_ref
        log_event(
            "tool.executed",
            component="tool_registry",
            tool_name=result.tool_name,
            outcome="success" if result.success else "failed",
            reason_code=result.error_code or "TOOL_EXECUTED",
            **metadata,
        )


_TRANSIENT_CONNECTOR_TOOL_FAILURES = frozenset(
    {
        "TOOL_EXECUTION_UNAVAILABLE",
        "TOOL_NOT_AVAILABLE",
        "METRIC_QUERY_UNAVAILABLE",
        "SNAPSHOT_QUERY_UNAVAILABLE",
        "AUTHORIZED_KNOWLEDGE_UNAVAILABLE",
    }
)


def _is_transient_tool_failure(result: ToolResult) -> bool:
    return not result.success and result.error_code in _TRANSIENT_CONNECTOR_TOOL_FAILURES


def create_read_only_tool_registry(
    *,
    commerce: CommerceStore,
    structured_metrics: ControlledMetricQueryService | None,
    authorized_rag: Any | None,
    finance_metrics: ControlledMetricQueryService | None = None,
    crm_metrics: ControlledMetricQueryService | None = None,
    snapshot_services: Mapping[str, "DomainSnapshotService"] | None = None,
    product_performance: "ProductPerformanceSnapshotService | None" = None,
) -> ToolRegistry:
    """注册受控只读能力；依赖缺失返回稳定工具错误。"""
    registry = ToolRegistry()
    adapter = public_synthetic_mock_adapter()
    registry.register(
        ToolDefinition(
            name="query_metric",
            description="按白名单指标和明确的业务日期范围（最多 31 天）查询已发布版本的聚合结果。",
            input_model=MetricToolInput,
            handler=adapter.bind("query_metric", _metric_handler(structured_metrics)),
            connector_contract=adapter.contract,
        )
    )
    registry.register(
        ToolDefinition(
            name="query_finance_metric",
            description="按财务白名单指标（报销金额）查询已发布财务版本的聚合结果。",
            input_model=MetricToolInput,
            handler=adapter.bind(
                "query_finance_metric",
                _metric_handler(finance_metrics, tool_name="query_finance_metric"),
            ),
            connector_contract=adapter.contract,
        )
    )
    registry.register(
        ToolDefinition(
            name="query_crm_metric",
            description="按 CRM 白名单指标（线索数/商机金额）查询已发布 CRM 版本的聚合结果。",
            input_model=MetricToolInput,
            handler=adapter.bind(
                "query_crm_metric",
                _metric_handler(crm_metrics, tool_name="query_crm_metric"),
            ),
            connector_contract=adapter.contract,
        )
    )
    snapshot_services = snapshot_services or {}
    registry.register(
        ToolDefinition(
            name="search_authorized_knowledge",
            description="仅检索当前已发布且已授权的知识库，并返回最相关的受控摘录。",
            input_model=AuthorizedKnowledgeToolInput,
            handler=adapter.bind("search_authorized_knowledge", _knowledge_handler(authorized_rag)),
            connector_contract=adapter.contract,
        )
    )
    registry.register(
        ToolDefinition(
            name="get_product",
            description="按商品编号读取商品名称、价格、库存和状态。",
            input_model=ProductToolInput,
            handler=adapter.bind("get_product", _product_handler(commerce)),
            connector_contract=adapter.contract,
        )
    )
    registry.register(
        ToolDefinition(
            name="list_inventory",
            description="读取公开合成库存快照中最多 20 个有库存商品的编号、名称、库存和状态。",
            input_model=InventoryListToolInput,
            handler=adapter.bind("list_inventory", _inventory_list_handler(commerce)),
            connector_contract=adapter.contract,
        )
    )
    registry.register(
        ToolDefinition(
            name="get_product_performance",
            description=(
                "按商品编号读取已发布的商品级销量、销售额、漏斗聚合、毛利与日期范围；"
                "不返回订单、访客身份或其他个人信息。"
            ),
            input_model=ProductPerformanceToolInput,
            handler=adapter.bind(
                "get_product_performance", _product_performance_handler(product_performance)
            ),
            connector_contract=adapter.contract,
        )
    )
    registry.register(
        ToolDefinition(
            name="get_order_snapshot",
            description="按订单编号读取不含个人信息的订单处理快照。",
            input_model=OrderSnapshotToolInput,
            handler=adapter.bind("get_order_snapshot", _order_handler(commerce)),
            connector_contract=adapter.contract,
        )
    )
    registry.register(
        ToolDefinition(
            name="get_expense_snapshot",
            description="按报销单编号读取已发布财务版本中的受控报销单快照。",
            input_model=ExpenseSnapshotToolInput,
            handler=adapter.bind(
                "get_expense_snapshot",
                _snapshot_handler(
                    snapshot_services.get("expense"),
                    tool_name="get_expense_snapshot",
                    id_attribute="expense_id",
                    not_found_code="EXPENSE_NOT_FOUND",
                ),
            ),
            connector_contract=adapter.contract,
        )
    )
    registry.register(
        ToolDefinition(
            name="get_lead_snapshot",
            description="按商机编号读取已发布 CRM 版本中的受控商机快照。",
            input_model=LeadSnapshotToolInput,
            handler=adapter.bind(
                "get_lead_snapshot",
                _snapshot_handler(
                    snapshot_services.get("lead"),
                    tool_name="get_lead_snapshot",
                    id_attribute="lead_id",
                    not_found_code="LEAD_NOT_FOUND",
                ),
            ),
            connector_contract=adapter.contract,
        )
    )
    registry.register(
        ToolDefinition(
            name="get_refund_snapshot",
            description="按退款单编号读取已发布客服版本中的受控退款单快照。",
            input_model=RefundSnapshotToolInput,
            handler=adapter.bind(
                "get_refund_snapshot",
                _snapshot_handler(
                    snapshot_services.get("refund"),
                    tool_name="get_refund_snapshot",
                    id_attribute="refund_id",
                    not_found_code="REFUND_NOT_FOUND",
                ),
            ),
            connector_contract=adapter.contract,
        )
    )
    # 工具实例必须与控制面的唯一只读合同完全一致；不能因依赖缺失而省略
    # 合同（依赖不可用时由 handler 返回受控错误），避免 Studio/策略/实际工具漂移。
    from app.multi_agent_control_plane import ALLOWED_READ_ONLY_TOOLS

    registered_names = {str(contract["name"]) for contract in registry.list_contracts()}
    if registered_names != set(ALLOWED_READ_ONLY_TOOLS):
        raise RuntimeError("TOOL_REGISTRY_CONTRACT_DRIFT")
    return registry


def _metric_handler(
    service: ControlledMetricQueryService | None,
    *,
    tool_name: str = "query_metric",
) -> ToolHandler:
    def handler(input_value: ToolInput) -> ToolResult:
        if service is None:
            return ToolResult(False, tool_name, error_code="TOOL_NOT_AVAILABLE")
        assert isinstance(input_value, MetricToolInput)
        try:
            result = service.execute(
                MetricQueryPlan(
                    metric=input_value.metric,
                    business_dates=input_value.business_dates,
                    source_system=service.source_system,
                )
            )
        except StructuredMetricError:
            return ToolResult(False, tool_name, error_code="METRIC_QUERY_UNAVAILABLE")
        evidence = result.evidence
        return ToolResult(
            True,
            tool_name,
            data={
                "answer": render_metric_query_result(result),
                "metric": evidence.metric,
                "business_dates": [value.isoformat() for value in evidence.business_dates],
                "data_version_key": evidence.data_version_key,
                "source_system": evidence.source_system,
            },
            internal_artifact=result,
        )

    return handler


def _snapshot_handler(
    service: "DomainSnapshotService | None",
    *,
    tool_name: str,
    id_attribute: str,
    not_found_code: str,
) -> ToolHandler:
    """域单据快照工具：服务缺失/编号未命中/受控错误都返回稳定错误码。"""

    def handler(input_value: ToolInput) -> ToolResult:
        if service is None:
            return ToolResult(False, tool_name, error_code="TOOL_NOT_AVAILABLE")
        source_id = str(getattr(input_value, id_attribute))
        try:
            result = service.lookup(source_id)
        except StructuredMetricError:
            return ToolResult(False, tool_name, error_code="SNAPSHOT_QUERY_UNAVAILABLE")
        if result is None:
            return ToolResult(False, tool_name, error_code=not_found_code)
        return ToolResult(
            True,
            tool_name,
            data={
                "kind_label": result.kind_label,
                "fields": [
                    {"label": label, "value": value} for label, value in result.labeled_values
                ],
                "data_version_key": result.data_version_key,
                "source_system": result.source_system,
            },
            internal_artifact=result,
        )

    return handler


def _knowledge_handler(authorized_rag: Any | None) -> ToolHandler:
    def handler(input_value: ToolInput) -> ToolResult:
        if authorized_rag is None:
            return ToolResult(False, "search_authorized_knowledge", error_code="TOOL_NOT_AVAILABLE")
        assert isinstance(input_value, AuthorizedKnowledgeToolInput)
        try:
            result: AuthorizedRagResult = authorized_rag.search(input_value.question, top_k=1)
        except AuthorizedRagError:
            return ToolResult(
                False, "search_authorized_knowledge", error_code="AUTHORIZED_KNOWLEDGE_UNAVAILABLE"
            )
        evidence = result.evidence
        return ToolResult(
            True,
            "search_authorized_knowledge",
            data={
                "answer": result.text,
                "sources": [
                    {
                        "source": source.source,
                        "position": source.position,
                        "score": source.score,
                        "document_version_id": source.document_version_id,
                    }
                    for source in result.sources
                ],
                "knowledge_base_version_key": evidence.knowledge_base_version_key,
                "retrieval_contract_version": evidence.retrieval_contract_version,
            },
            internal_artifact=result,
        )

    return handler


def _product_handler(commerce: CommerceStore) -> ToolHandler:
    def handler(input_value: ToolInput) -> ToolResult:
        assert isinstance(input_value, ProductToolInput)
        product = commerce.get_product(input_value.product_id)
        if product is None:
            return ToolResult(False, "get_product", error_code="PRODUCT_NOT_FOUND")
        return ToolResult(
            True,
            "get_product",
            data={
                "product_id": product.product_id,
                "name": product.name,
                "price": product.price,
                "stock": product.stock,
                "status": product.status,
            },
            internal_artifact=product,
        )

    return handler


def _inventory_list_handler(commerce: CommerceStore) -> ToolHandler:
    def handler(input_value: ToolInput) -> ToolResult:
        assert isinstance(input_value, InventoryListToolInput)
        provenance = getattr(commerce, "inventory_provenance", None)
        if commerce.catalog_source == "database" and provenance is None:
            return ToolResult(False, "list_inventory", error_code="MISSING_INVENTORY_SNAPSHOT")
        items = [
            {
                "product_id": product.product_id,
                "name": product.name,
                "stock": product.stock,
                "status": product.status,
            }
            for product in commerce.list_products()
            if product.stock is not None and product.stock > 0
        ][: input_value.limit]
        return ToolResult(
            True,
            "list_inventory",
            data={
                "items": items,
                "data_version_key": provenance["data_version_key"]
                if provenance
                else "public-synthetic-v1",
                "source_system": provenance["source_system"]
                if provenance
                else "public-synthetic-catalog",
            },
        )

    return handler


def _product_performance_handler(
    service: "ProductPerformanceSnapshotService | None",
) -> ToolHandler:
    def handler(input_value: ToolInput) -> ToolResult:
        if service is None:
            return ToolResult(False, "get_product_performance", error_code="TOOL_NOT_AVAILABLE")
        assert isinstance(input_value, ProductPerformanceToolInput)
        snapshot = service.lookup(input_value.product_id)
        if snapshot is None:
            return ToolResult(
                False,
                "get_product_performance",
                error_code="PRODUCT_PERFORMANCE_NOT_FOUND",
            )
        return ToolResult(
            True,
            "get_product_performance",
            data={
                "product_id": snapshot.product_id,
                "business_date_start": snapshot.business_date_start.isoformat(),
                "business_date_end": snapshot.business_date_end.isoformat(),
                "paid_sales_quantity": snapshot.paid_sales_quantity,
                "paid_sales_amount": f"{snapshot.paid_sales_amount:.2f}",
                "impressions": snapshot.impressions,
                "product_page_visits": snapshot.product_page_visits,
                "add_to_cart_count": snapshot.add_to_cart_count,
                "paid_order_count": snapshot.paid_order_count,
                "gross_profit_amount": f"{snapshot.gross_profit_amount:.2f}",
                "visit_to_paid_order_rate": (
                    f"{service.rate(snapshot.paid_order_count, snapshot.product_page_visits):.2f}%"
                    if service.rate(snapshot.paid_order_count, snapshot.product_page_visits)
                    is not None
                    else None
                ),
                "cart_to_paid_order_rate": (
                    f"{service.rate(snapshot.paid_order_count, snapshot.add_to_cart_count):.2f}%"
                    if service.rate(snapshot.paid_order_count, snapshot.add_to_cart_count)
                    is not None
                    else None
                ),
                "currency": "CNY",
                "data_version_key": snapshot.data_version_key,
                "source_system": snapshot.source_system,
            },
            internal_artifact=snapshot,
        )

    return handler


def _order_handler(commerce: CommerceStore) -> ToolHandler:
    def handler(input_value: ToolInput) -> ToolResult:
        assert isinstance(input_value, OrderSnapshotToolInput)
        order = commerce.get_order(input_value.order_id)
        if order is None:
            return ToolResult(False, "get_order_snapshot", error_code="ORDER_NOT_FOUND")
        return ToolResult(
            True,
            "get_order_snapshot",
            data={
                "order_id": order.order_id,
                "product_id": order.product_id,
                "product_name": order.product_name,
                "amount": order.amount,
                "status": order.status,
                "logistics": order.logistics,
            },
            internal_artifact=order,
        )

    return handler
