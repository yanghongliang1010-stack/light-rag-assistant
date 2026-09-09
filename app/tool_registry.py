"""Pi 与 QA Core 共用的只读业务工具注册表。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any, Callable, Mapping

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.authorized_rag import AuthorizedRagError, AuthorizedRagResult
from app.commerce import CommerceStore
from app.observability import log_event

if TYPE_CHECKING:
    from app.domain_snapshots import DomainSnapshotService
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
    """工具调用者的最小权限上下文；当前产品范围仅允许负责人只读调用。"""

    actor_role: str
    read_only: bool = True


@dataclass(frozen=True)
class ToolResult:
    success: bool
    tool_name: str
    data: dict[str, object] | None = None
    error_code: str | None = None


ToolHandler = Callable[[ToolInput], ToolResult]


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    input_model: type[ToolInput]
    handler: ToolHandler
    required_role: str = "owner"
    read_only: bool = True

    def public_contract(self) -> dict[str, object]:
        """给后续 Pi Extension 使用的固定工具描述，不包含处理器实现。"""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_model.model_json_schema(),
            "required_role": self.required_role,
            "read_only": self.read_only,
        }


class ToolRegistry:
    """集中处理工具注册、白名单、权限、参数校验、执行和安全日志。"""

    def __init__(self) -> None:
        self._definitions: dict[str, ToolDefinition] = {}

    def register(self, definition: ToolDefinition) -> None:
        if not definition.name or definition.name in self._definitions:
            raise ValueError("TOOL_REGISTRATION_INVALID")
        if not definition.read_only:
            raise ValueError("TOOL_WRITE_OPERATION_FORBIDDEN")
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
            return self._failure(name, "TOOL_NOT_FOUND")
        if not context.read_only or context.actor_role != definition.required_role:
            return self._failure(name, "TOOL_ACCESS_DENIED")
        try:
            parsed = definition.input_model.model_validate(dict(arguments))
        except ValidationError:
            return self._failure(name, "TOOL_ARGUMENT_INVALID")
        try:
            result = definition.handler(parsed)
        except Exception:
            return self._failure(name, "TOOL_EXECUTION_UNAVAILABLE")
        self._log_result(result)
        return result

    def _failure(self, name: str, error_code: str) -> ToolResult:
        result = ToolResult(success=False, tool_name=name, error_code=error_code)
        self._log_result(result)
        return result

    @staticmethod
    def _log_result(result: ToolResult) -> None:
        log_event(
            "tool.executed",
            component="tool_registry",
            tool_name=result.tool_name,
            outcome="success" if result.success else "failed",
            reason_code=result.error_code or "TOOL_EXECUTED",
        )


def create_read_only_tool_registry(
    *,
    commerce: CommerceStore,
    structured_metrics: ControlledMetricQueryService | None,
    authorized_rag: Any | None,
    finance_metrics: ControlledMetricQueryService | None = None,
    crm_metrics: ControlledMetricQueryService | None = None,
    snapshot_services: Mapping[str, "DomainSnapshotService"] | None = None,
) -> ToolRegistry:
    """注册受控只读能力（零售四项 + 阶段 14 多域五项）；依赖缺失返回稳定工具错误。"""
    registry = ToolRegistry()
    registry.register(
        ToolDefinition(
            name="query_metric",
            description="按白名单指标和明确的业务日期范围（最多 31 天）查询已发布版本的聚合结果。",
            input_model=MetricToolInput,
            handler=_metric_handler(structured_metrics),
        )
    )
    registry.register(
        ToolDefinition(
            name="query_finance_metric",
            description="按财务白名单指标（报销金额）查询已发布财务版本的聚合结果。",
            input_model=MetricToolInput,
            handler=_metric_handler(finance_metrics, tool_name="query_finance_metric"),
        )
    )
    registry.register(
        ToolDefinition(
            name="query_crm_metric",
            description="按 CRM 白名单指标（线索数/商机金额）查询已发布 CRM 版本的聚合结果。",
            input_model=MetricToolInput,
            handler=_metric_handler(crm_metrics, tool_name="query_crm_metric"),
        )
    )
    snapshot_services = snapshot_services or {}
    registry.register(
        ToolDefinition(
            name="search_authorized_knowledge",
            description="仅检索当前已发布且已授权的知识库，并返回最相关的受控摘录。",
            input_model=AuthorizedKnowledgeToolInput,
            handler=_knowledge_handler(authorized_rag),
        )
    )
    registry.register(
        ToolDefinition(
            name="get_product",
            description="按商品编号读取商品名称、价格、库存和状态。",
            input_model=ProductToolInput,
            handler=_product_handler(commerce),
        )
    )
    registry.register(
        ToolDefinition(
            name="get_order_snapshot",
            description="按订单编号读取不含个人信息的订单处理快照。",
            input_model=OrderSnapshotToolInput,
            handler=_order_handler(commerce),
        )
    )
    registry.register(
        ToolDefinition(
            name="get_expense_snapshot",
            description="按报销单编号读取已发布财务版本中的受控报销单快照。",
            input_model=ExpenseSnapshotToolInput,
            handler=_snapshot_handler(
                snapshot_services.get("expense"),
                tool_name="get_expense_snapshot",
                id_attribute="expense_id",
                not_found_code="EXPENSE_NOT_FOUND",
            ),
        )
    )
    registry.register(
        ToolDefinition(
            name="get_lead_snapshot",
            description="按商机编号读取已发布 CRM 版本中的受控商机快照。",
            input_model=LeadSnapshotToolInput,
            handler=_snapshot_handler(
                snapshot_services.get("lead"),
                tool_name="get_lead_snapshot",
                id_attribute="lead_id",
                not_found_code="LEAD_NOT_FOUND",
            ),
        )
    )
    registry.register(
        ToolDefinition(
            name="get_refund_snapshot",
            description="按退款单编号读取已发布客服版本中的受控退款单快照。",
            input_model=RefundSnapshotToolInput,
            handler=_snapshot_handler(
                snapshot_services.get("refund"),
                tool_name="get_refund_snapshot",
                id_attribute="refund_id",
                not_found_code="REFUND_NOT_FOUND",
            ),
        )
    )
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
        )

    return handler
