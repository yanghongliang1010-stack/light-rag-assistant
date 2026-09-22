# =============================================================================
# QA Core 模块说明：backend/app/tools.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""可被文档管理流程调用的两个本地只读工具。"""

from __future__ import annotations

from dataclasses import dataclass

from app.document_store import DocumentStore
from app.retrieval import SearchResult

TOOL_DEFINITIONS = [
    {
        "name": "list_documents",
        "description": "当用户询问已上传、已有或全部文档时调用，返回真实文档列表。",
        "parameters": {},
    },
    {
        "name": "search_documents",
        "description": "当用户要求按关键词搜索、查找文档时调用。",
        "parameters": {"keyword": "要搜索的关键词"},
    },
]


@dataclass(frozen=True)
class ToolResult:
    name: str
    argument: str | None
    answer: str
    sources: list[SearchResult]


def choose_tool(question: str) -> tuple[str, str | None] | None:
    """第一个可解释的工具选择器，后续可替换为云端模型的原生 Tool Calling。"""
    normalized = question.strip().lower()
    list_phrases = (
        "哪些文档",
        "上传了什么",
        "上传的文件",
        "文档列表",
        "列出文档",
        "已有文档",
        "有哪些文件",
    )
    if any(phrase in normalized for phrase in list_phrases):
        return "list_documents", None

    search_phrases = ("搜索", "查找", "找一下", "搜索文档", "查找文档")
    for phrase in search_phrases:
        if phrase in normalized:
            keyword = normalized.split(phrase, maxsplit=1)[1].strip(" ：:？?")
            return "search_documents", keyword or None
    return None


def execute_tool(name: str, store: DocumentStore, argument: str | None = None) -> ToolResult:
    if name == "list_documents":
        documents = store.list()
        if not documents:
            answer = "目前还没有上传文档。"
        else:
            names = "、".join(document.filename for document in documents)
            answer = f"目前已上传 {len(documents)} 份文档：{names}。"
        return ToolResult(name=name, argument=None, answer=answer, sources=[])

    if name == "search_documents":
        if not argument:
            return ToolResult(
                name=name,
                argument=None,
                answer="请在“搜索”后写出关键词，例如：搜索 RAG。",
                sources=[],
            )
        results = store.retriever().search(argument, top_k=3)
        matched_results = [result for result in results if result.score > 0]
        matched_names = list(dict.fromkeys(result.source for result in matched_results))
        answer = (
            f"按关键词“{argument}”找到相关文档：{'、'.join(matched_names)}。"
            if matched_names
            else f"没有找到包含“{argument}”的相关文档。"
        )
        return ToolResult(name=name, argument=argument, answer=answer, sources=matched_results)

    raise ValueError(f"未知工具：{name}")
