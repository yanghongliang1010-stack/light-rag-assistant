# =============================================================================
# QA Core 模块说明：backend/app/service.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""电商问答演示的路由与工具编排服务。"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from time import perf_counter

from app.ai_metrics import ai_runtime_metrics
from app.authorized_rag import AuthorizedRagError, AuthorizedRagService, RagEvidence
from app.chat import answer_question
from app.commerce import CommerceStore
from app.document_store import DocumentStore
from app.evidence_boundary import (
    clarification_boundary,
    mixed_error_boundary,
    rag_error_boundary,
    structured_error_boundary,
    unavailable_boundary,
)
from app.execution_records import (
    ExecutionRecordError,
    ExecutionVersionRecord,
    SqlExecutionRecorder,
    utc_now,
)
from app.memory import ORDER_PATTERN, PRODUCT_PATTERN, ConversationMemory
from app.mixed_analysis import (
    ConfiguredMixedEvidenceComposer,
    MixedAnalysisError,
    MixedAnalysisService,
    MixedEvidenceComposer,
    MixedModelError,
    render_evidence_only_bundle,
    render_external_model_fallback,
)
from app.observability import log_event
from app.product_performance import ProductPerformanceSnapshotService
from app.retrieval import SearchResult
from app.routing import (
    TREND_RANGE_PATTERN,
    Intent,
    RouteDecision,
    _mock_inventory_snapshot_enabled,
    route_question,
)
from app.structured_metrics import (
    CRM_METRIC_AGGREGATIONS,
    FINANCE_METRIC_AGGREGATIONS,
    RETAIL_METRIC_AGGREGATIONS,
    ControlledMetricQueryService,
    MetricEvidence,
    StructuredMetricError,
    render_metric_query_result,
    render_trend_query_result,
)
from app.tool_registry import ToolAccessContext, create_read_only_tool_registry
from app.tools import choose_tool, execute_tool

_AFTERSALES_RULE_PHRASES = (
    "售后规则",
    "售后政策",
    "售后流程",
    "退款政策",
    "退货政策",
    "七天无理由",
)


def _asks_aftersales_rules(question: str) -> bool:
    """售后规则查询在无授权文档时使用 Q017 专属原因码。"""
    normalized = question.strip().lower()
    return any(phrase in normalized for phrase in _AFTERSALES_RULE_PHRASES)


@dataclass(frozen=True)
class AssistantResult:
    answer: str
    sources: list[SearchResult]
    decision: RouteDecision
    session_id: str
    resolved_question: str
    tool_name: str | None = None
    tool_names: tuple[str, ...] = ()
    tool_argument: str | None = None
    answer_mode: str = "local_tool"
    needs_human_confirmation: bool = False
    memory_facts: dict[str, str] | None = None
    retrieval_mode: str = "not_applicable"
    rerank_applied: bool = False
    degraded_reason: str | None = None
    metric_evidence: MetricEvidence | None = None
    rag_evidence: RagEvidence | None = None
    prompt_contract_version: str | None = None
    model_runtime_ref: str | None = None
    model_runtime_mode: str = "NO_MODEL_POLICY"
    execution_agent_key: str | None = None
    execution_workflow_key: str | None = None
    execution_policy_ref: str | None = None
    execution_id: str | None = None
    agent_run_id: str | None = None


class EcommerceAssistant:
    def __init__(
        self,
        documents: DocumentStore,
        commerce: CommerceStore,
        memory: ConversationMemory,
        *,
        structured_metrics: ControlledMetricQueryService | None = None,
        finance_metrics: ControlledMetricQueryService | None = None,
        crm_metrics: ControlledMetricQueryService | None = None,
        authorized_rag: AuthorizedRagService | None = None,
        mixed_analysis: MixedAnalysisService | None = None,
        mixed_evidence_composer: MixedEvidenceComposer | None = None,
        product_performance: ProductPerformanceSnapshotService | None = None,
        execution_recorder: SqlExecutionRecorder | None = None,
    ) -> None:
        self.documents = documents
        self.commerce = commerce
        self.memory = memory
        self.structured_metrics = structured_metrics
        self.finance_metrics = finance_metrics
        self.crm_metrics = crm_metrics
        self.authorized_rag = authorized_rag
        self.mixed_analysis = mixed_analysis
        self.mixed_evidence_composer = mixed_evidence_composer
        self.product_performance = product_performance
        self.execution_recorder = execution_recorder

    def handle(self, session_id: str, question: str) -> AssistantResult:
        started_at = utc_now()
        started_clock = perf_counter()
        resolved = self.memory.resolve(session_id, question)
        decision = route_question(resolved)
        log_event(
            "query.routed",
            component="router",
            route_decision=decision.intent.value,
            reason_code=decision.reason_code,
            outcome="success",
        )

        if decision.intent == Intent.HUMAN_CONFIRMATION:
            result = self._human_confirmation(session_id, question, resolved, decision)
        elif decision.intent == Intent.SYSTEM_INFO:
            result = self._system_info(session_id, question, resolved, decision)
        elif decision.intent in {
            Intent.STRUCTURED_METRIC,
            Intent.TREND_METRIC,
            Intent.FINANCE_METRIC,
            Intent.CRM_METRIC,
        }:
            result = self._structured_metric(session_id, question, resolved, decision)
        elif decision.intent in {Intent.EXPENSE_QUERY, Intent.LEAD_QUERY, Intent.REFUND_QUERY}:
            result = self._native_unavailable(
                session_id, question, resolved, decision, "SNAPSHOT_SERVICE_NOT_CONFIGURED"
            )
        elif decision.intent == Intent.RAG_DOCUMENT:
            result = self._rag_document(session_id, question, resolved, decision)
        elif decision.intent == Intent.MIXED_ANALYSIS:
            result = self._mixed_analysis(session_id, question, resolved, decision)
        elif decision.intent in {
            Intent.CLARIFY,
            Intent.UNAVAILABLE,
        }:
            result = self._formal_route_boundary(session_id, question, resolved, decision)
        elif decision.intent == Intent.DOCUMENT_MANAGEMENT:
            result = self._document_management(session_id, question, resolved, decision)
        elif decision.intent == Intent.PRODUCT_QUERY:
            result = self._product_query(session_id, question, resolved, decision)
        elif decision.intent == Intent.INVENTORY_QUERY:
            result = self._inventory_query(session_id, question, resolved, decision)
        elif decision.intent == Intent.PRODUCT_ANALYSIS:
            result = self._product_analysis(session_id, question, resolved, decision)
        elif decision.intent == Intent.ORDER_QUERY:
            result = self._order_query(session_id, question, resolved, decision)
        else:
            result = self._knowledge_qa(session_id, question, resolved, decision)
        ai_runtime_metrics.record_query_completed(degraded=result.degraded_reason is not None)
        execution_id = self._record_execution(result, started_at, started_clock)
        return replace(result, execution_id=execution_id) if execution_id is not None else result

    def _mixed_analysis(
        self, session_id: str, question: str, resolved: str, decision: RouteDecision
    ) -> AssistantResult:
        if self.mixed_analysis is None:
            return self._formal_route_boundary(session_id, question, resolved, decision)
        try:
            bundle = self.mixed_analysis.prepare(resolved)
            ai_runtime_metrics.record_rag_result(has_sources=True)
            log_event("query.retrieved", component="rag", outcome="success")
        except MixedAnalysisError as error:
            _record_mixed_rag_metric(str(error))
            boundary = mixed_error_boundary(str(error))
            self.memory.record(session_id, question, boundary.answer)
            return self._result(
                boundary.answer,
                decision,
                session_id,
                resolved,
                answer_mode=boundary.answer_mode,
                degraded_reason=boundary.reason_code,
            )
        composer = self.mixed_evidence_composer
        if composer is None:
            composer = ConfiguredMixedEvidenceComposer()
        try:
            composed = composer.compose(resolved, bundle)
            ai_runtime_metrics.record_model_success(
                prompt_tokens=composed.prompt_tokens,
                completion_tokens=composed.completion_tokens,
            )
            log_event("query.model_organized", component="model", outcome="success")
        except MixedModelError as error:
            _record_model_error_metric(str(error))
            is_external_fallback = str(error).startswith("EXTERNAL_MODEL_UNAVAILABLE:")
            answer = (
                render_external_model_fallback(bundle)
                if is_external_fallback
                else render_evidence_only_bundle(bundle)
            )
            self.memory.record(session_id, question, answer)
            return self._result(
                answer,
                decision,
                session_id,
                resolved,
                sources=bundle.rag_result.sources,
                answer_mode=(
                    "mixed_local_evidence_fallback"
                    if is_external_fallback
                    else "mixed_evidence_only"
                ),
                retrieval_mode=bundle.rag_result.evidence.retrieval_mode,
                metric_evidence=bundle.metric_result.evidence,
                rag_evidence=bundle.rag_result.evidence,
                degraded_reason=(
                    "EXTERNAL_MODEL_UNAVAILABLE_FALLBACK_LOCAL_EVIDENCE"
                    if is_external_fallback
                    else str(error)
                ),
            )
        answer = composed.text
        self.memory.record(session_id, question, answer)
        return self._result(
            answer,
            decision,
            session_id,
            resolved,
            sources=bundle.rag_result.sources,
            answer_mode="mixed_model_organized",
            retrieval_mode=bundle.rag_result.evidence.retrieval_mode,
            metric_evidence=bundle.metric_result.evidence,
            rag_evidence=bundle.rag_result.evidence,
            degraded_reason=None,
            prompt_contract_version=composed.prompt_contract_version,
            model_runtime_ref=composed.model_runtime_ref,
            model_runtime_mode=composed.model_runtime_mode,
        )

    def _rag_document(
        self, session_id: str, question: str, resolved: str, decision: RouteDecision
    ) -> AssistantResult:
        if self.authorized_rag is None:
            if _asks_aftersales_rules(resolved):
                boundary = unavailable_boundary("MISSING_AUTHORIZED_AFTERSALES_RULES")
                self.memory.record(session_id, question, boundary.answer)
                return self._result(
                    boundary.answer,
                    decision,
                    session_id,
                    resolved,
                    answer_mode=boundary.answer_mode,
                    degraded_reason=boundary.reason_code,
                )
            return self._formal_route_boundary(session_id, question, resolved, decision)
        try:
            rag_result = self.authorized_rag.search(resolved)
            ai_runtime_metrics.record_rag_result(has_sources=bool(rag_result.sources))
            log_event("query.retrieved", component="rag", outcome="success")
        except AuthorizedRagError as error:
            ai_runtime_metrics.record_rag_unavailable()
            boundary = rag_error_boundary(str(error))
            self.memory.record(session_id, question, boundary.answer)
            return self._result(
                boundary.answer,
                decision,
                session_id,
                resolved,
                answer_mode=boundary.answer_mode,
                degraded_reason=boundary.reason_code,
            )
        if not rag_result.sources:
            boundary = unavailable_boundary(
                "MISSING_AUTHORIZED_AFTERSALES_RULES"
                if _asks_aftersales_rules(resolved)
                else "NO_RELEVANT_AUTHORIZED_EVIDENCE"
            )
            self.memory.record(session_id, question, boundary.answer)
            return self._result(
                boundary.answer,
                decision,
                session_id,
                resolved,
                answer_mode=boundary.answer_mode,
                retrieval_mode=rag_result.evidence.retrieval_mode,
                rag_evidence=rag_result.evidence,
                degraded_reason=boundary.reason_code,
            )
        self.memory.record(session_id, question, rag_result.text)
        return self._result(
            rag_result.text,
            decision,
            session_id,
            resolved,
            sources=rag_result.sources,
            answer_mode="authorized_rag",
            retrieval_mode=rag_result.evidence.retrieval_mode,
            rerank_applied=True,
            rag_evidence=rag_result.evidence,
        )

    def _structured_metric(
        self, session_id: str, question: str, resolved: str, decision: RouteDecision
    ) -> AssistantResult:
        service, tool_name, allowed_metrics = {
            Intent.STRUCTURED_METRIC: (
                self.structured_metrics,
                "query_metric",
                RETAIL_METRIC_AGGREGATIONS,
            ),
            Intent.TREND_METRIC: (
                self.structured_metrics,
                "query_metric",
                RETAIL_METRIC_AGGREGATIONS,
            ),
            Intent.FINANCE_METRIC: (
                self.finance_metrics,
                "query_finance_metric",
                FINANCE_METRIC_AGGREGATIONS,
            ),
            Intent.CRM_METRIC: (self.crm_metrics, "query_crm_metric", CRM_METRIC_AGGREGATIONS),
        }[decision.intent]
        if service is None:
            return self._native_unavailable(
                session_id, question, resolved, decision, "METRIC_SERVICE_NOT_CONFIGURED"
            )
        try:
            metric_result = service.execute_question(resolved)
            if metric_result.plan.metric not in allowed_metrics:
                raise StructuredMetricError("METRIC_NOT_ALLOWLISTED")
        except StructuredMetricError as error:
            boundary = structured_error_boundary(str(error))
            self.memory.record(session_id, question, boundary.answer)
            return self._result(
                boundary.answer,
                decision,
                session_id,
                resolved,
                answer_mode=boundary.answer_mode,
                degraded_reason=boundary.reason_code,
            )
        # Domain intents remain finance/CRM even when their validated SQL plan
        # covers a near-N-day trend, so presentation follows the question scope.
        is_trend = TREND_RANGE_PATTERN.search(resolved) is not None
        answer = (
            render_trend_query_result(metric_result)
            if is_trend
            else render_metric_query_result(metric_result)
        )
        self.memory.record(session_id, question, answer)
        return self._result(
            answer,
            decision,
            session_id,
            resolved,
            tool_name=tool_name,
            tool_names=(tool_name,),
            answer_mode="controlled_trend" if is_trend else "controlled_metric",
            metric_evidence=metric_result.evidence,
        )

    def _native_unavailable(
        self,
        session_id: str,
        question: str,
        resolved: str,
        decision: RouteDecision,
        reason_code: str,
    ) -> AssistantResult:
        boundary = unavailable_boundary(reason_code)
        answer = (
            "当前无法回答：该业务域的指标查询服务未配置。"
            if reason_code == "METRIC_SERVICE_NOT_CONFIGURED"
            else boundary.answer
        )
        self.memory.record(session_id, question, answer)
        return self._result(
            answer,
            decision,
            session_id,
            resolved,
            answer_mode=boundary.answer_mode,
            degraded_reason=boundary.reason_code,
        )

    def _formal_route_boundary(
        self, session_id: str, question: str, resolved: str, decision: RouteDecision
    ) -> AssistantResult:
        """阶段 7 首项只决定链路，不让旧演示工具代替正式事实或文档证据。"""
        answers = {
            Intent.STRUCTURED_METRIC: "已识别为结构化指标查询。下一步将只针对已发布数据版本生成受限查询计划；当前不会执行演示数据计算。",
            Intent.RAG_DOCUMENT: "已识别为文档检索问题。下一步只会检索已授权且可追溯的文档；当前不会用未验证资料生成规则结论。",
            Intent.MIXED_ANALYSIS: "已识别为混合分析问题。后续会先计算结构化事实，再独立检索授权规则；当前不会给出经营结论。",
        }
        if decision.intent == Intent.CLARIFY:
            boundary = clarification_boundary(decision.reason_code)
        elif decision.intent == Intent.UNAVAILABLE:
            boundary = unavailable_boundary(decision.reason_code)
        else:
            boundary = None
        answer = boundary.answer if boundary is not None else answers[decision.intent]
        self.memory.record(session_id, question, answer)
        return self._result(
            answer,
            decision,
            session_id,
            resolved,
            answer_mode=boundary.answer_mode if boundary is not None else "routing_only",
            degraded_reason=(
                boundary.reason_code
                if boundary is not None
                else "formal_query_execution_not_implemented"
            ),
        )

    def _human_confirmation(
        self, session_id: str, question: str, resolved: str, decision: RouteDecision
    ) -> AssistantResult:
        order_id = _match(ORDER_PATTERN, resolved)
        suffix = f"（订单 {order_id}）" if order_id else ""
        answer = f"该请求可能改变订单或资金状态{suffix}。演示版不会执行写操作，请由人工客服核验身份、订单和操作范围后处理。"
        self.memory.record(session_id, question, answer, order_id=order_id)
        return self._result(
            answer,
            decision,
            session_id,
            resolved,
            tool_name="request_human_confirmation",
            needs_human_confirmation=True,
        )

    def _system_info(
        self, session_id: str, question: str, resolved: str, decision: RouteDecision
    ) -> AssistantResult:
        """解释当前能力边界，不依赖知识库或触发模型调用。"""
        answer = (
            "我是优点智能AI辅助系统的零售运营助手。涉及“结构化经营数据 + 已授权运营资料”的"
            "混合问答，当前使用 DeepSeek deepseek-v4-flash 组织已验证证据；"
            "商品、订单、销量和销售额等事实仍由本地受控数据与规则计算，不由模型猜测。\n\n"
            "你可以直接问：指定日期的销售额或销量、商品或订单查询、已发布的运营规则与 SOP。"
            "若要做混合分析，请同时给出日期范围和需要参考的已发布规则。"
        )
        self.memory.record(session_id, question, answer)
        return self._result(
            answer,
            decision,
            session_id,
            resolved,
            answer_mode="system_info",
        )

    def _document_management(
        self, session_id: str, question: str, resolved: str, decision: RouteDecision
    ) -> AssistantResult:
        selected = choose_tool(resolved)
        if not selected:
            if "上传" in resolved:
                answer = "请使用 POST /api/v1/documents 上传 UTF-8 TXT 文档；聊天接口不会代替用户写入文件。"
                self.memory.record(session_id, question, answer)
                return self._result(
                    answer, decision, session_id, resolved, tool_name="explain_document_upload"
                )
            selected = ("list_documents", None)
        name, argument = selected
        tool_result = execute_tool(name, self.documents, argument)
        self.memory.record(session_id, question, tool_result.answer)
        return self._result(
            tool_result.answer,
            decision,
            session_id,
            resolved,
            sources=tool_result.sources,
            tool_name=name,
            tool_argument=argument,
        )

    def _product_query(
        self, session_id: str, question: str, resolved: str, decision: RouteDecision
    ) -> AssistantResult:
        product_id = _match(PRODUCT_PATTERN, resolved)
        products = (
            [self.commerce.get_product(product_id)]
            if product_id
            else self.commerce.search_products(resolved)
        )
        products = [item for item in products if item is not None]
        if not products:
            answer = "没有找到对应商品。可提供商品编号（如 P1001）或更完整的商品名称。"
            remembered_product = product_id
        else:
            shown = products[:3]
            answer = (
                "；".join(
                    f"{item.product_id} {item.name}，价格 {item.price:.2f} 元，库存 {item.stock if item.stock is not None else '暂无快照'}，状态 {item.status}"
                    for item in shown
                )
                + f"。数据来源：{self.commerce.catalog_source_label}。"
            )
            remembered_product = shown[0].product_id if len(shown) == 1 else product_id
        self.memory.record(session_id, question, answer, product_id=remembered_product)
        return self._result(
            answer,
            decision,
            session_id,
            resolved,
            tool_name="get_product" if product_id else "search_products",
            tool_names=("get_product",) if product_id else ("search_products",),
            tool_argument=product_id or question,
        )

    def _inventory_query(
        self, session_id: str, question: str, resolved: str, decision: RouteDecision
    ) -> AssistantResult:
        # A catalog's stock field is only a snapshot in explicitly enabled
        # public Mock modes. Recheck here so a stale route cannot bypass it.
        if self.commerce.catalog_source != "database" and (
            not _mock_inventory_snapshot_enabled() or self.commerce.catalog_source != "bundled"
        ):
            return self._native_unavailable(
                session_id, question, resolved, decision, "MISSING_INVENTORY_SNAPSHOT"
            )
        if self.commerce.catalog_source == "database" and not any(
            item.stock is not None for item in self.commerce.list_products()
        ):
            return self._native_unavailable(
                session_id, question, resolved, decision, "MISSING_INVENTORY_SNAPSHOT"
            )
        registry = create_read_only_tool_registry(
            commerce=self.commerce,
            structured_metrics=self.structured_metrics,
            finance_metrics=self.finance_metrics,
            crm_metrics=self.crm_metrics,
            authorized_rag=self.authorized_rag,
        )
        result = registry.execute(
            "list_inventory", {}, context=ToolAccessContext(actor_role="owner")
        )
        if not result.success or result.data is None:
            return self._native_unavailable(
                session_id,
                question,
                resolved,
                decision,
                result.error_code or "TOOL_EXECUTION_UNAVAILABLE",
            )
        items = result.data["items"]
        if items:
            entries = "\n".join(
                f"- {item['product_id']} {item['name']}：库存 {item['stock']}，状态 {item['status']}"
                for item in items
            )
            label = (
                "已发布库存快照"
                if self.commerce.catalog_source == "database"
                else "公开合成库存快照"
            )
            answer = f"{label}（展示 {len(items)} 项）：\n{entries}"
        else:
            answer = (
                "已提供快照的商品中没有可用库存。"
                if self.commerce.catalog_source == "database"
                else "公开合成库存快照中没有可用库存。"
            )
        answer += (
            f"\n\n来源：{result.data['source_system']}；"
            f"版本：{result.data['data_version_key']}。"
            + (
                "这是已提供的库存快照，不表示实时库存。"
                if self.commerce.catalog_source == "database"
                else "仅用于公开合成测试。"
            )
        )
        self.memory.record(session_id, question, answer)
        return self._result(
            answer,
            decision,
            session_id,
            resolved,
            tool_name="list_inventory",
            tool_names=("list_inventory",),
        )

    def _product_analysis(
        self, session_id: str, question: str, resolved: str, decision: RouteDecision
    ) -> AssistantResult:
        """以商品事实与商品级经营快照生成受限建议，不用目录资料冒充分析。"""
        product_id = _match(PRODUCT_PATTERN, resolved)
        products = (
            [self.commerce.get_product(product_id)]
            if product_id
            else self.commerce.search_products(resolved)
        )
        products = [item for item in products if item is not None]
        if len(products) != 1:
            answer = (
                "要做商品经营分析，请先明确一款商品，例如“分析 P1001 怎么卖得更好”。"
                "我会先读取商品资料和该商品的经营快照，再给出受限建议。"
            )
            self.memory.record(session_id, question, answer)
            return self._result(
                answer,
                decision,
                session_id,
                resolved,
                answer_mode="clarify_required",
                degraded_reason="MISSING_PRODUCT_SCOPE",
            )

        product = products[0]
        snapshot = (
            self.product_performance.lookup(product.product_id)
            if self.product_performance is not None
            else None
        )
        tool_names = ("get_product", "get_product_performance")
        if snapshot is None:
            answer = (
                f"已找到 {product.product_id} {product.name}，但当前没有该商品的已发布经营快照，"
                "因此不能根据目录价格或库存猜测销量、转化或推广效果。"
                "请先补充商品级销量、销售额和日期范围，再进行经营分析。"
            )
            self.memory.record(session_id, question, answer, product_id=product.product_id)
            return self._result(
                answer,
                decision,
                session_id,
                resolved,
                tool_names=tool_names,
                answer_mode="evidence_unavailable",
                degraded_reason="MISSING_PRODUCT_PERFORMANCE_SNAPSHOT",
            )

        answer = (
            f"基于商品资料和商品经营快照，{product.product_id} {product.name} 当前目录价为"
            f" {product.price:.2f} 元、目录库存 {product.stock}、状态 {product.status}；"
            f"在 {snapshot.business_date_start.isoformat()} 至 {snapshot.business_date_end.isoformat()} 的"
            f"已支付聚合为 {snapshot.paid_sales_quantity} 件、{snapshot.paid_sales_amount:.2f} CNY。\n\n"
            f"漏斗聚合为曝光 {snapshot.impressions}、商品页访问 {snapshot.product_page_visits}、"
            f"加购 {snapshot.add_to_cart_count}、已支付订单 {snapshot.paid_order_count}；"
            f"访问到支付订单转化率 {self.product_performance.rate(snapshot.paid_order_count, snapshot.product_page_visits) or Decimal('0.00'):.2f}%，"
            f"加购到支付订单转化率 {self.product_performance.rate(snapshot.paid_order_count, snapshot.add_to_cart_count) or Decimal('0.00'):.2f}%，"
            f"聚合毛利 {snapshot.gross_profit_amount:.2f} CNY。\n\n"
            "建议先做三项可验证动作：\n"
            "1. 围绕“主动降噪 + 双设备连接”分别写通勤和办公两版卖点，并以商品页访问到支付订单转化率作为同周期比较指标；\n"
            "2. 在详情页或直播中用短场景演示先解释降噪，再演示双设备切换；同时观察加购到支付订单转化率，避免只看曝光；\n"
            "3. 持续核对销量、销售额、聚合毛利与库存。价格竞争力、投产和售后原因仍需要已授权的竞品、投放、退款字段，当前不会推断。\n\n"
            f"数据范围：{snapshot.source_system}，版本 {snapshot.data_version_key}。"
            "以上是基于已提供字段的运营建议，不把公开合成快照表述为真实经营表现。"
        )
        self.memory.record(session_id, question, answer, product_id=product.product_id)
        return self._result(
            answer,
            decision,
            session_id,
            resolved,
            tool_names=tool_names,
            answer_mode="product_analysis",
            model_runtime_mode="TEMPLATE_ONLY",
        )

    def _order_query(
        self, session_id: str, question: str, resolved: str, decision: RouteDecision
    ) -> AssistantResult:
        order_id = _match(ORDER_PATTERN, resolved)
        order = self.commerce.get_order(order_id) if order_id else None
        if not order_id:
            answer = (
                "请提供订单编号，例如 ORD-10001。演示数据不按手机号或姓名查询，以避免泄露个人信息。"
            )
        elif not order:
            answer = f"未找到订单 {order_id}。请检查编号后重试。"
        else:
            answer = (
                f"订单 {order.order_id}：{order.product_name}，金额 {order.amount:.2f} 元，"
                f"状态 {order.status}，物流 {order.logistics}。"
            )
        self.memory.record(session_id, question, answer, order_id=order_id)
        return self._result(
            answer,
            decision,
            session_id,
            resolved,
            tool_name="get_order",
            tool_argument=order_id,
        )

    def _knowledge_qa(
        self, session_id: str, question: str, resolved: str, decision: RouteDecision
    ) -> AssistantResult:
        try:
            answer = answer_question(resolved, self.documents.retriever())
        except ValueError:
            text = (
                "我目前还没有可用于这类问题的本地说明资料。你可以直接查询商品、订单、"
                "指定日期的销售额或销量；运营规则和 SOP 请先在“知识库”页面发布后再提问。"
            )
            self.memory.record(session_id, question, text)
            return self._result(
                text,
                decision,
                session_id,
                resolved,
                answer_mode="capability_guidance",
                degraded_reason="MISSING_LOCAL_KNOWLEDGE_DOCUMENTS",
            )
        self.memory.record(session_id, question, answer.text)
        return self._result(
            answer.text,
            decision,
            session_id,
            resolved,
            sources=answer.sources,
            answer_mode=answer.mode,
            retrieval_mode=answer.retrieval_mode,
            rerank_applied=answer.rerank_applied,
            degraded_reason=answer.degraded_reason,
        )

    def _result(
        self,
        answer: str,
        decision: RouteDecision,
        session_id: str,
        resolved_question: str,
        *,
        sources: list[SearchResult] | None = None,
        tool_name: str | None = None,
        tool_names: tuple[str, ...] = (),
        tool_argument: str | None = None,
        answer_mode: str = "local_tool",
        needs_human_confirmation: bool = False,
        retrieval_mode: str = "not_applicable",
        rerank_applied: bool = False,
        degraded_reason: str | None = None,
        metric_evidence: MetricEvidence | None = None,
        rag_evidence: RagEvidence | None = None,
        prompt_contract_version: str | None = None,
        model_runtime_ref: str | None = None,
        model_runtime_mode: str = "NO_MODEL_POLICY",
    ) -> AssistantResult:
        normalized_tool_names = tuple(dict.fromkeys(tool_names))
        return AssistantResult(
            answer=answer,
            sources=sources or [],
            decision=decision,
            session_id=session_id,
            resolved_question=resolved_question,
            tool_name=tool_name,
            tool_names=normalized_tool_names,
            tool_argument=tool_argument,
            answer_mode=answer_mode,
            needs_human_confirmation=needs_human_confirmation,
            memory_facts=self.memory.facts(session_id),
            retrieval_mode=retrieval_mode,
            rerank_applied=rerank_applied,
            degraded_reason=degraded_reason,
            metric_evidence=metric_evidence,
            rag_evidence=rag_evidence,
            prompt_contract_version=prompt_contract_version,
            model_runtime_ref=model_runtime_ref,
            model_runtime_mode=model_runtime_mode,
        )

    def _record_execution(
        self, result: AssistantResult, started_at: object, started_clock: float
    ) -> str | None:
        if self.execution_recorder is None:
            return None
        finished_at = utc_now()
        metric = result.metric_evidence
        rag = result.rag_evidence
        record = ExecutionVersionRecord(
            route_decision=result.decision.intent.value,
            outcome_code=result.answer_mode,
            reason_code=result.degraded_reason or result.decision.reason_code,
            data_version_id=metric.data_version_id if metric is not None else None,
            knowledge_base_version_id=(rag.knowledge_base_version_id if rag is not None else None),
            metric_contract_version="metric-dataco-v0.3" if metric is not None else None,
            prompt_contract_version=result.prompt_contract_version,
            retrieval_contract_version=(
                rag.retrieval_contract_version if rag is not None else None
            ),
            model_runtime_ref=result.model_runtime_ref,
            model_runtime_mode=result.model_runtime_mode,
            answer_mode=result.answer_mode,
            started_at=started_at,  # type: ignore[arg-type]
            finished_at=finished_at,
            latency_ms=max(0, round((perf_counter() - started_clock) * 1_000)),
        )
        try:
            return self.execution_recorder.record(record)
        except ExecutionRecordError as error:
            raise RuntimeError("EXECUTION_RECORDING_FAILED") from error


def _match(pattern: object, text: str) -> str | None:
    match = pattern.search(text)  # type: ignore[attr-defined]
    return match.group(0).upper().replace("_", "-") if match else None


def _record_mixed_rag_metric(error_code: str) -> None:
    """混合链路只有真正进入 RAG 后才记录其无结果或不可用状态。"""
    if error_code == "RAG_EVIDENCE_EMPTY":
        ai_runtime_metrics.record_rag_result(has_sources=False)
    elif error_code.startswith("RAG_EVIDENCE_UNAVAILABLE:"):
        ai_runtime_metrics.record_rag_unavailable()


def _record_model_error_metric(error_code: str) -> None:
    """使用固定失败类别聚合，绝不把提供商异常文本变成指标内容。"""
    if error_code.startswith("MODEL_NOT_CONFIGURED:"):
        ai_runtime_metrics.record_model_not_configured()
    elif error_code.startswith("EXTERNAL_MODEL_UNAVAILABLE:"):
        ai_runtime_metrics.record_model_failure(mode="external")
    elif error_code.startswith("LOCAL_MODEL_UNAVAILABLE:"):
        ai_runtime_metrics.record_model_failure(mode="local")
    else:
        ai_runtime_metrics.record_model_failure(mode="other")
