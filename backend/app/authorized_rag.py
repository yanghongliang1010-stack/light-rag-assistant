# =============================================================================
# QA Core 模块说明：backend/app/authorized_rag.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""仅检索已授权、有效且已发布知识库中的文档。"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.hybrid_retrieval import KeywordRetriever, reciprocal_rank_fusion, rerank_local
from app.knowledge_chunking import (
    ChildChunk,
    ChunkingConfig,
    KnowledgeChunkingError,
    KnowledgeContentBlock,
    chunk_document,
    normalize_content_blocks,
)
from app.retrieval import (
    RetrievalOutcome,
    SearchResult,
    SparseTfidfIndex,
    TfidfRetriever,
    cosine_similarity,
    tokenize,
    vectorize_sparse_tfidf,
)
from app.retrieval_answerability import (
    facet_evidence_rank,
    question_facets,
    select_answerable_evidence,
)


class AuthorizedRagError(ValueError):
    """授权、有效期或知识库发布门禁不满足时的稳定错误。"""


@dataclass(frozen=True)
class AuthorizedDocument:
    """已经过来源和使用授权确认的单一文档版本。"""

    document_version_id: str
    source_name: str
    text: str
    content_blocks: tuple[KnowledgeContentBlock, ...] = ()
    authorization_state: str = "authorized"
    effective: bool = True


@dataclass(frozen=True)
class IndexedChildChunk:
    """发布事务中已切分、向量化并持久化的子块。"""

    document: AuthorizedDocument
    child: ChildChunk
    vector: dict[str, float]


@dataclass(frozen=True)
class PublishedKnowledgeBase:
    """不可变的授权知识库快照；候选快照不能提供检索。"""

    knowledge_base_version_id: str
    version_key: str
    retrieval_contract_version: str
    visibility_state: str
    documents: tuple[AuthorizedDocument, ...]
    chunking_config: ChunkingConfig = ChunkingConfig()
    indexed_children: tuple[IndexedChildChunk, ...] = ()
    vector_index: SparseTfidfIndex | None = None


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
        self._uses_persisted_vectors = bool(
            knowledge_base.indexed_children and knowledge_base.vector_index
        )
        if self._uses_persisted_vectors:
            self._chunks = [
                (indexed.document, indexed.child) for indexed in knowledge_base.indexed_children
            ]
            self._vectors = [indexed.vector for indexed in knowledge_base.indexed_children]
            self._vector_index = knowledge_base.vector_index
            self._retriever: TfidfRetriever | None = None
        else:
            self._chunks = []
            for document in knowledge_base.documents:
                try:
                    _, children = chunk_document(
                        document_version_id=document.document_version_id,
                        content_blocks=(
                            normalize_content_blocks(content_blocks=document.content_blocks)
                            if document.content_blocks
                            else normalize_content_blocks(text=document.text)
                        ),
                        chunking_config=knowledge_base.chunking_config,
                    )
                except KnowledgeChunkingError as error:
                    raise AuthorizedRagError("DOCUMENT_VERSION_INVALID") from error
                self._chunks.extend((document, child) for child in children)
            self._retriever = TfidfRetriever(
                [chunk.text for _, chunk in self._chunks],
                sources=[document.source_name for document, _ in self._chunks],
            )
        self._keyword = KeywordRetriever(
            [chunk.text for _, chunk in self._chunks],
            sources=[document.source_name for document, _ in self._chunks],
        )

    def search(self, question: str, *, top_k: int = 3) -> AuthorizedRagResult:
        if not question.strip():
            raise AuthorizedRagError("QUESTION_REQUIRED")
        if type(top_k) is not int or top_k <= 0:
            raise AuthorizedRagError("TOP_K_REQUIRED")
        outcome = self._retrieve(question)
        ranked_sources = _parent_context_results(outcome, self._chunks, top_k=len(self._chunks))
        # Top-K 约束作用于去重父块，不能再把多证据问题固定截成一个片段。
        eligible = select_answerable_evidence(question, ranked_sources)
        facets = question_facets(question)
        if facets:
            # 子问题分别召回，但所有候选仍接受原问题的权限、实体和事实约束。
            leaders = []
            seen_documents = set()
            allowed = {(item.document_version_id, item.parent_chunk_id) for item in eligible}
            for facet in facets:
                ranked = _parent_context_results(
                    self._retrieve(facet), self._chunks, top_k=len(self._chunks)
                )
                ranked.sort(key=lambda item: facet_evidence_rank(facet, item), reverse=True)
                for item in ranked:
                    if (
                        item.document_version_id,
                        item.parent_chunk_id,
                    ) in allowed and item.document_version_id not in seen_documents:
                        leaders.append(item)
                        seen_documents.add(item.document_version_id)
                        break
            if re.search(r"负责|角色|权限", question):
                leaders.sort(
                    key=lambda item: bool(re.search(r"负责|审核者|编辑者|权限|访客", item.text)),
                    reverse=True,
                )
            chosen = {(item.document_version_id, item.parent_chunk_id) for item in leaders}
            # 填充优先来自不同文档，避免长干扰文档占据多个 Top-K 槽。
            diverse = [item for item in eligible if item.document_version_id not in seen_documents]
            remainder = [
                item
                for item in eligible
                if (item.document_version_id, item.parent_chunk_id) not in chosen
                and item not in diverse
            ]
            eligible = leaders + diverse + remainder
        sources = eligible[:top_k]
        evidence = RagEvidence(
            knowledge_base_version_id=self.knowledge_base.knowledge_base_version_id,
            knowledge_base_version_key=self.knowledge_base.version_key,
            retrieval_contract_version=self.knowledge_base.retrieval_contract_version,
            retrieval_mode=(
                "authorized_local_bm25_sparse_tfidf_rrf_parent_child_v4"
                if self._uses_persisted_vectors
                else "authorized_local_bm25_tfidf_rrf_parent_child_v4"
            ),
        )
        return AuthorizedRagResult(
            text=_render_answer(sources, evidence),
            sources=sources,
            evidence=evidence,
        )

    def _retrieve(self, question: str) -> RetrievalOutcome:
        if not self._uses_persisted_vectors:
            assert self._retriever is not None
            vector_results = self._retriever.search(question, top_k=len(self._chunks))
        else:
            assert self._vector_index is not None
            query_vector = vectorize_sparse_tfidf(question, self._vector_index)
            vector_results = [
                SearchResult(
                    text=child.text,
                    score=cosine_similarity(query_vector, vector),
                    position=position,
                    source=document.source_name,
                )
                for position, ((document, child), vector) in enumerate(
                    zip(self._chunks, self._vectors), start=1
                )
            ]
            vector_results.sort(key=lambda result: result.score, reverse=True)
        fused = reciprocal_rank_fusion(
            [
                self._keyword.search(question, top_k=len(self._chunks)),
                vector_results,
            ],
            top_k=len(self._chunks),
        )
        # 短语恰好跨父块边界时，普通子块没有完整词项。只在真实相邻父块
        # 的边界发现查询词时加入桥接上下文，引用两个实际父块而不伪造存储块。
        fused.extend(self._boundary_contexts(question))
        return RetrievalOutcome(
            results=rerank_local(question, fused, top_k=len(fused)) if fused else [],
            mode="local_bm25_sparse_tfidf_rrf_coverage_rerank",
            rerank_applied=True,
        )

    def _boundary_contexts(self, question: str) -> list[SearchResult]:
        query_tokens = set(tokenize(question))
        parents: list[tuple[int, AuthorizedDocument, ChildChunk]] = []
        seen: set[str] = set()
        for position, (document, child) in enumerate(self._chunks, start=1):
            if child.parent_chunk_id not in seen:
                seen.add(child.parent_chunk_id)
                parents.append((position, document, child))
        results: list[SearchResult] = []
        for (position, document, left), (_, next_document, right) in zip(parents, parents[1:]):
            if (
                document.document_version_id != next_document.document_version_id
                or left.parent_chunk_id.rsplit(":p", 1)[0]
                != right.parent_chunk_id.rsplit(":p", 1)[0]
            ):
                continue
            prefix = left.parent_text[-64:]
            suffix = right.parent_text[:64]
            bridge = prefix + suffix
            boundary = len(prefix)
            spans_boundary = any(
                token in bridge[max(0, boundary - len(token) + 1) : boundary + len(token) - 1]
                and token not in prefix
                and token not in suffix
                for token in query_tokens
            )
            if not spans_boundary:
                continue
            results.append(
                SearchResult(
                    text=left.parent_text + right.parent_text,
                    score=1.0,
                    position=len(self._chunks) + len(results) + 1,
                    source=document.source_name,
                    document_version_id=document.document_version_id,
                    child_chunk_id=left.chunk_id,
                    parent_chunk_id=left.parent_chunk_id,
                    content_kind=left.content_kind,
                    matched_text=bridge,
                    context_parent_chunk_ids=(left.parent_chunk_id, right.parent_chunk_id),
                )
            )
        return results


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
            or (not document.text.strip() and not document.content_blocks)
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
    excerpts = "\n".join(f"- {source.text}" for source in sources)
    return f"以下内容仅来自已授权文档（未调用模型）：\n{excerpts}\n{version}。"


def _parent_context_results(
    outcome: RetrievalOutcome,
    chunks: list[tuple[AuthorizedDocument, ChildChunk]],
    *,
    top_k: int,
) -> list[SearchResult]:
    """子块负责召回；同一父块只返回一次完整上下文，防止重叠窗口重复展示。"""
    results: list[SearchResult] = []
    returned_parents: set[str] = set()
    for item in outcome.results:
        if item.score <= 0:
            continue
        if item.context_parent_chunk_ids:
            if any(parent in returned_parents for parent in item.context_parent_chunk_ids):
                continue
            returned_parents.update(item.context_parent_chunk_ids)
            results.append(item)
            if len(results) == top_k:
                break
            continue
        document, child = chunks[item.position - 1]
        if child.parent_chunk_id in returned_parents:
            continue
        returned_parents.add(child.parent_chunk_id)
        results.append(
            SearchResult(
                text=child.parent_text,
                score=item.score,
                position=item.position,
                source=document.source_name,
                document_version_id=document.document_version_id,
                child_chunk_id=child.chunk_id,
                parent_chunk_id=child.parent_chunk_id,
                content_kind=child.content_kind,
                matched_text=child.text,
            )
        )
        if len(results) == top_k:
            break
    return results
