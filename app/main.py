"""NES-AI 前置问答能力独立演示版的 FastAPI 入口。"""

from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile, status

from app.commerce import CommerceStore
from app.document_store import DocumentStore
from app.memory import ConversationMemory
from app.schemas import (
    ChatRequest,
    ChatResponse,
    DocumentResponse,
    HealthResponse,
    OrderResponse,
    ProductResponse,
    SourceResponse,
)
from app.service import EcommerceAssistant
from app.settings import bailian_rag_status


app = FastAPI(
    title="NES-AI 电商智能问答 Core",
    description="2026 年整理的独立开源演示版：意图路由、只读工具、会话记忆和可降级 RAG。",
    version="1.1.0",
)
store = DocumentStore(Path("data"))
commerce_store = CommerceStore(Path("data"))
conversation_memory = ConversationMemory()
assistant = EcommerceAssistant(store, commerce_store, conversation_memory)


@app.get("/health", response_model=HealthResponse, summary="健康检查（兼容入口）")
@app.get("/api/v1/health", response_model=HealthResponse, summary="健康检查")
def health() -> HealthResponse:
    configured, rag_status = bailian_rag_status()
    return HealthResponse(
        status="ok",
        service="nes-ai-qa-core",
        version="1.1.0",
        llm_required=False,
        cloud_rag_configured=configured,
        cloud_rag_status=rag_status,
    )


@app.post(
    "/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="上传 TXT 文档（兼容入口）",
)
@app.post(
    "/api/v1/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="上传 TXT 文档",
)
async def upload_document(file: UploadFile = File(...)) -> DocumentResponse:
    try:
        document = store.add(file.filename or "unnamed.txt", await file.read())
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error
    return DocumentResponse(**document.__dict__)


@app.get("/documents", response_model=list[DocumentResponse], summary="查看文档（兼容入口）")
@app.get("/api/v1/documents", response_model=list[DocumentResponse], summary="查看文档")
def list_documents() -> list[DocumentResponse]:
    return [DocumentResponse(**document.__dict__) for document in store.list()]


@app.post("/chat", response_model=ChatResponse, summary="电商问答（兼容入口）")
@app.post("/api/v1/chat", response_model=ChatResponse, summary="电商问答与只读工具路由")
def chat(request: ChatRequest) -> ChatResponse:
    try:
        result = assistant.handle(request.session_id, request.question)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)) from error
    return ChatResponse(
        answer=result.answer,
        sources=[
            SourceResponse(filename=source.source, position=source.position, text=source.text, score=source.score)
            for source in result.sources
        ],
        tool_name=result.tool_name,
        tool_argument=result.tool_argument,
        session_id=result.session_id,
        intent=result.decision.intent.value,
        routing_reason=result.decision.reason,
        resolved_question=result.resolved_question,
        answer_mode=result.answer_mode,
        needs_human_confirmation=result.needs_human_confirmation,
        memory_facts=result.memory_facts or {},
        retrieval_mode=result.retrieval_mode,
        rerank_applied=result.rerank_applied,
        degraded_reason=result.degraded_reason,
    )


@app.get("/api/v1/products", response_model=list[ProductResponse], summary="只读查询商品")
def search_products(keyword: str = Query(default="", max_length=100)) -> list[ProductResponse]:
    return [ProductResponse(**item.__dict__) for item in commerce_store.search_products(keyword)]


@app.get("/api/v1/products/{product_id}", response_model=ProductResponse, summary="按编号只读查询商品")
def get_product(product_id: str) -> ProductResponse:
    product = commerce_store.get_product(product_id)
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="未找到商品")
    return ProductResponse(**product.__dict__)


@app.get("/api/v1/orders/{order_id}", response_model=OrderResponse, summary="按编号只读查询模拟订单")
def get_order(order_id: str) -> OrderResponse:
    order = commerce_store.get_order(order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="未找到订单")
    return OrderResponse(**order.__dict__)
