"""FastAPI 接口的输入与输出格式。"""

from pydantic import BaseModel, Field


class DocumentResponse(BaseModel):
    id: str
    filename: str
    chunk_count: int


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1_000, description="要向知识库提问的问题")
    session_id: str = Field(default="demo-session", min_length=1, max_length=80, description="用于隔离上下文的会话编号")


class SourceResponse(BaseModel):
    filename: str
    position: int
    text: str
    score: float


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceResponse]
    tool_name: str | None = None
    tool_argument: str | None = None
    session_id: str = "demo-session"
    intent: str = "knowledge_qa"
    routing_reason: str = ""
    resolved_question: str = ""
    answer_mode: str = "local_tool"
    needs_human_confirmation: bool = False
    memory_facts: dict[str, str] = Field(default_factory=dict)
    retrieval_mode: str = "not_applicable"
    rerank_applied: bool = False
    degraded_reason: str | None = None


class ProductResponse(BaseModel):
    product_id: str
    name: str
    price: float
    stock: int
    status: str
    description: str


class OrderResponse(BaseModel):
    order_id: str
    product_id: str
    product_name: str
    amount: float
    status: str
    logistics: str


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    llm_required: bool
    cloud_rag_configured: bool = False
    cloud_rag_status: str = ""
