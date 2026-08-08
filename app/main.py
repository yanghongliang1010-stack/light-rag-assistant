"""第 3 阶段 FastAPI 服务入口。"""

from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile, status

from app.chat import answer_question
from app.document_store import DocumentStore
from app.schemas import ChatRequest, ChatResponse, DocumentResponse, SourceResponse
from app.tools import choose_tool, execute_tool


app = FastAPI(title="轻量知识库助手", version="0.1.0")
store = DocumentStore(Path("data"))


@app.post("/documents", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED, summary="上传 TXT 文档")
async def upload_document(file: UploadFile = File(...)) -> DocumentResponse:
    try:
        document = store.add(file.filename or "unnamed.txt", await file.read())
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error
    return DocumentResponse(**document.__dict__)


@app.get("/documents", response_model=list[DocumentResponse], summary="查看已上传文档")
def list_documents() -> list[DocumentResponse]:
    return [DocumentResponse(**document.__dict__) for document in store.list()]


@app.post("/chat", response_model=ChatResponse, summary="根据文档回答问题")
def chat(request: ChatRequest) -> ChatResponse:
    try:
        selected_tool = choose_tool(request.question)
        if selected_tool:
            tool_name, tool_argument = selected_tool
            tool_result = execute_tool(tool_name, store, tool_argument)
            return ChatResponse(
                answer=tool_result.answer,
                sources=[
                    SourceResponse(filename=source.source, position=source.position, text=source.text, score=source.score)
                    for source in tool_result.sources
                ],
                tool_name=tool_result.name,
                tool_argument=tool_result.argument,
            )
        answer = answer_question(request.question, store.retriever())
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)) from error
    return ChatResponse(
        answer=answer.text,
        sources=[
            SourceResponse(filename=source.source, position=source.position, text=source.text, score=source.score)
            for source in answer.sources
        ],
    )
