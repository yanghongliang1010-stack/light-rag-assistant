"""FastAPI 接口的输入与输出格式。"""

from pydantic import BaseModel, Field


class DocumentResponse(BaseModel):
    id: str
    filename: str
    chunk_count: int


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1_000, description="要向知识库提问的问题")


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
