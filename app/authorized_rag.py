"""仅检索已授权、有效且已发布知识库中的文档。"""

from __future__ import annotations

from dataclasses import dataclass

from app.retrieval import SearchResult, TfidfRetriever, split_text


class AuthorizedRagError(ValueError):
    """授权、有效期或知识库发布门禁不满足时的稳定错误。"""


@dataclass(frozen=True)
class AuthorizedDocument:
    """已经过来源和使用授权确认的单一文档版本。"""

    document_version_id: str
    source_name: str
    text: str
    authorization_state: str = "authorized"
    effective: bool = True


@dataclass(frozen=True)
class PublishedKnowledgeBase:
    """不可变的授权知识库快照；候选快照不能提供检索。"""

    knowledge_base_version_id: str
    version_key: str
    retrieval_contract_version: str
    visibility_state: str
    documents: tuple[AuthorizedDocument, ...]


@dataclass(frozen=True)
class RagEvidence:
    """RAG 回答必须返回的知识库版本凭证。"""

    knowledge_base_version_id: str
    knowledge_base_version_key: str
    retrieval_contract_version: str
    retrieval_mode: str


@dataclass(frozen=True)
class AuthorizedRagResult:
    text: str
    sources: list[SearchResult]
    evidence: RagEvidence


class AuthorizedRagService:
    """本地只读检索已发布授权文档，不为演示资料或模型留回退路径。"""

    def __init__(self, knowledge_base: PublishedKnowledgeBase) -> None:
        _validate_published_knowledge_base(knowledge_base)
        self.knowledge_base = knowledge_base
        self._chunks: list[tuple[AuthorizedDocument, str]] = []
        for document in knowledge_base.documents:
            self._chunks.extend((document, chunk) for chunk in split_text(document.text))
        self._retriever = TfidfRetriever(
            [chunk for _, chunk in self._chunks],
            sources=[document.source_name for document, _ in self._chunks],
        )

    def search(self, question: str, *, top_k: int = 3) -> AuthorizedRagResult:
        if not question.strip():
            raise AuthorizedRagError("QUESTION_REQUIRED")
        outcome = self._retriever.retrieve(question, top_k=top_k)
        ranked_sources = [
            SearchResult(
                text=item.text,
                score=item.score,
                position=item.position,
                source=self._chunks[item.position - 1][0].source_name,
                document_version_id=self._chunks[item.position - 1][0].document_version_id,
            )
            for item in outcome.results
            if item.score > 0
        ]
        sources = _select_primary_document(ranked_sources)
        evidence = RagEvidence(
            knowledge_base_version_id=self.knowledge_base.knowledge_base_version_id,
            knowledge_base_version_key=self.knowledge_base.version_key,
            retrieval_contract_version=self.knowledge_base.retrieval_contract_version,
            retrieval_mode="authorized_local_tfidf",
        )
        return AuthorizedRagResult(
            text=_render_answer(sources, evidence),
            sources=sources,
            evidence=evidence,
        )


def _select_primary_document(sources: list[SearchResult]) -> list[SearchResult]:
    """只展示最高相关资料的片段，避免不同资料在同一回答中相互干扰。"""
    if not sources:
        return []
    primary_document_id = sources[0].document_version_id
    return [source for source in sources if source.document_version_id == primary_document_id]


def _validate_published_knowledge_base(knowledge_base: PublishedKnowledgeBase) -> None:
    if knowledge_base.visibility_state != "published":
        raise AuthorizedRagError("KNOWLEDGE_BASE_NOT_PUBLISHED")
    if not knowledge_base.documents:
        raise AuthorizedRagError("MISSING_AUTHORIZED_DOCUMENTS")
    if not knowledge_base.knowledge_base_version_id or not knowledge_base.version_key:
        raise AuthorizedRagError("KNOWLEDGE_BASE_VERSION_REQUIRED")
    if not knowledge_base.retrieval_contract_version:
        raise AuthorizedRagError("RETRIEVAL_CONTRACT_VERSION_REQUIRED")
    for document in knowledge_base.documents:
        if (
            not document.document_version_id
            or not document.source_name
            or not document.text.strip()
        ):
            raise AuthorizedRagError("DOCUMENT_VERSION_INVALID")
        if document.authorization_state != "authorized" or not document.effective:
            raise AuthorizedRagError("MISSING_AUTHORIZED_DOCUMENTS")


def _render_answer(sources: list[SearchResult], evidence: RagEvidence) -> str:
    version = (
        f"知识库版本：{evidence.knowledge_base_version_key}（{evidence.knowledge_base_version_id}）"
    )
    if not sources:
        return f"已授权资料中没有足够信息。{version}；未调用模型。"
    excerpts = "\n".join(f"- {source.text}" for source in sources[:2])
    return f"以下内容仅来自已授权文档（未调用模型）：\n{excerpts}\n{version}。"
