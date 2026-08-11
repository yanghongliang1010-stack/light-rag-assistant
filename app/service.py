"""电商问答演示的路由与工具编排服务。"""

from __future__ import annotations

from dataclasses import dataclass

from app.chat import answer_question
from app.commerce import CommerceStore
from app.document_store import DocumentStore
from app.memory import ConversationMemory, ORDER_PATTERN, PRODUCT_PATTERN
from app.retrieval import SearchResult
from app.routing import Intent, RouteDecision, route_question
from app.tools import choose_tool, execute_tool


@dataclass(frozen=True)
class AssistantResult:
    answer: str
    sources: list[SearchResult]
    decision: RouteDecision
    session_id: str
    resolved_question: str
    tool_name: str | None = None
    tool_argument: str | None = None
    answer_mode: str = "local_tool"
    needs_human_confirmation: bool = False
    memory_facts: dict[str, str] | None = None
    retrieval_mode: str = "not_applicable"
    rerank_applied: bool = False
    degraded_reason: str | None = None


class EcommerceAssistant:
    def __init__(self, documents: DocumentStore, commerce: CommerceStore, memory: ConversationMemory) -> None:
        self.documents = documents
        self.commerce = commerce
        self.memory = memory

    def handle(self, session_id: str, question: str) -> AssistantResult:
        resolved = self.memory.resolve(session_id, question)
        decision = route_question(resolved)

        if decision.intent == Intent.HUMAN_CONFIRMATION:
            result = self._human_confirmation(session_id, question, resolved, decision)
        elif decision.intent == Intent.DOCUMENT_MANAGEMENT:
            result = self._document_management(session_id, question, resolved, decision)
        elif decision.intent == Intent.PRODUCT_QUERY:
            result = self._product_query(session_id, question, resolved, decision)
        elif decision.intent == Intent.ORDER_QUERY:
            result = self._order_query(session_id, question, resolved, decision)
        else:
            result = self._knowledge_qa(session_id, question, resolved, decision)
        return result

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

    def _document_management(
        self, session_id: str, question: str, resolved: str, decision: RouteDecision
    ) -> AssistantResult:
        selected = choose_tool(resolved)
        if not selected:
            if "上传" in resolved:
                answer = "请使用 POST /api/v1/documents 上传 UTF-8 TXT 文档；聊天接口不会代替用户写入文件。"
                self.memory.record(session_id, question, answer)
                return self._result(answer, decision, session_id, resolved, tool_name="explain_document_upload")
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
        products = [self.commerce.get_product(product_id)] if product_id else self.commerce.search_products(resolved)
        products = [item for item in products if item is not None]
        if not products:
            answer = "没有找到对应商品。可提供商品编号（如 P1001）或更完整的商品名称。"
            remembered_product = product_id
        else:
            shown = products[:3]
            answer = "；".join(
                f"{item.product_id} {item.name}，价格 {item.price:.2f} 元，库存 {item.stock}，状态 {item.status}"
                for item in shown
            ) + "。"
            remembered_product = shown[0].product_id if len(shown) == 1 else product_id
        self.memory.record(session_id, question, answer, product_id=remembered_product)
        return self._result(
            answer,
            decision,
            session_id,
            resolved,
            tool_name="get_product" if product_id else "search_products",
            tool_argument=product_id or question,
        )

    def _order_query(
        self, session_id: str, question: str, resolved: str, decision: RouteDecision
    ) -> AssistantResult:
        order_id = _match(ORDER_PATTERN, resolved)
        order = self.commerce.get_order(order_id) if order_id else None
        if not order_id:
            answer = "请提供订单编号，例如 ORD-10001。演示数据不按手机号或姓名查询，以避免泄露个人信息。"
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
        answer = answer_question(resolved, self.documents.retriever())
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
        tool_argument: str | None = None,
        answer_mode: str = "local_tool",
        needs_human_confirmation: bool = False,
        retrieval_mode: str = "not_applicable",
        rerank_applied: bool = False,
        degraded_reason: str | None = None,
    ) -> AssistantResult:
        return AssistantResult(
            answer=answer,
            sources=sources or [],
            decision=decision,
            session_id=session_id,
            resolved_question=resolved_question,
            tool_name=tool_name,
            tool_argument=tool_argument,
            answer_mode=answer_mode,
            needs_human_confirmation=needs_human_confirmation,
            memory_facts=self.memory.facts(session_id),
            retrieval_mode=retrieval_mode,
            rerank_applied=rerank_applied,
            degraded_reason=degraded_reason,
        )


def _match(pattern: object, text: str) -> str | None:
    match = pattern.search(text)  # type: ignore[attr-defined]
    return match.group(0).upper().replace("_", "-") if match else None
