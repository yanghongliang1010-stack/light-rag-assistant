# =============================================================================
# QA Core 模块说明：backend/app/retrieval.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""把文本切段，并用轻量的 TF-IDF 向量检索最相关段落。"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class SearchResult:
    """一次检索命中的文本段。"""

    text: str
    score: float
    position: int
    source: str = "未知文档"
    document_version_id: str | None = None
    child_chunk_id: str | None = None
    parent_chunk_id: str | None = None
    content_kind: str = "text"
    matched_text: str | None = None


@dataclass(frozen=True)
class RetrievalOutcome:
    """检索结果及本次实际采用的检索路径。"""

    results: list[SearchResult]
    mode: str = "tfidf_local"
    rerank_applied: bool = False
    degraded_reason: str | None = None


@dataclass(frozen=True)
class SparseTfidfIndex:
    """可持久化的本地稀疏 TF-IDF 词表统计，不包含原始文档正文。"""

    document_count: int
    document_frequency: dict[str, int]


class Retriever(Protocol):
    """本地和云端检索器共同遵守的最小接口。"""

    def search(self, question: str, top_k: int = 3) -> list[SearchResult]: ...

    def retrieve(self, question: str, top_k: int = 3) -> RetrievalOutcome: ...


def split_text(text: str, chunk_size: int = 120) -> list[str]:
    """按句子边界累积文本，切成长度接近 chunk_size 的小段。"""
    if chunk_size <= 0:
        raise ValueError("chunk_size 必须大于 0")

    sentences = [
        item.strip() for item in re.split(r"(?<=[。！？.!?])\s*|\n+", text) if item.strip()
    ]
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        if len(sentence) > chunk_size:
            if current:
                chunks.append(current)
                current = ""
            pieces = [
                sentence[index : index + chunk_size]
                for index in range(0, len(sentence), chunk_size)
            ]
            chunks.extend(pieces[:-1])
            current = pieces[-1]
            continue
        if current and len(current) + len(sentence) > chunk_size:
            chunks.append(current)
            current = sentence
        else:
            current += sentence
    if current:
        chunks.append(current)
    return chunks


def tokenize(text: str) -> list[str]:
    """同时处理英文单词和中文双字词，使初学示例无需额外安装分词库。"""
    normalized = text.lower()
    words = re.findall(r"[a-z0-9_]+", normalized)
    chinese = "".join(re.findall(r"[\u4e00-\u9fff]", normalized))
    bigrams = [chinese[index : index + 2] for index in range(len(chinese) - 1)]
    return words + bigrams


class TfidfRetriever:
    """一套可读、无第三方依赖的 TF-IDF + 余弦相似度检索器。"""

    def __init__(self, chunks: list[str], sources: list[str] | None = None) -> None:
        if not chunks:
            raise ValueError("至少需要一个文本段")
        self.chunks = chunks
        self.sources = sources or ["未知文档"] * len(chunks)
        if len(self.sources) != len(chunks):
            raise ValueError("sources 的数量必须与文本段数量相同")
        self.chunk_counts = [Counter(tokenize(chunk)) for chunk in chunks]
        self.index = build_sparse_tfidf_index_from_counts(self.chunk_counts)
        self.document_frequency = Counter(self.index.document_frequency)

    def search(self, question: str, top_k: int = 3) -> list[SearchResult]:
        return self.retrieve(question, top_k=top_k).results

    def retrieve(self, question: str, top_k: int = 3) -> RetrievalOutcome:
        if top_k <= 0:
            raise ValueError("top_k 必须大于 0")
        query_vector = vectorize_sparse_tfidf(question, self.index)
        results: list[SearchResult] = []
        for position, (chunk, counts, source) in enumerate(
            zip(self.chunks, self.chunk_counts, self.sources), start=1
        ):
            score = cosine_similarity(
                query_vector, vectorize_sparse_tfidf_counts(counts, self.index)
            )
            results.append(SearchResult(text=chunk, score=score, position=position, source=source))
        ranked = sorted(results, key=lambda result: result.score, reverse=True)[:top_k]
        return RetrievalOutcome(results=ranked)


def build_sparse_tfidf_index(chunks: list[str]) -> SparseTfidfIndex:
    """为一个已发布知识库的所有子块创建可存储的词频统计。"""
    return build_sparse_tfidf_index_from_counts([Counter(tokenize(chunk)) for chunk in chunks])


def build_sparse_tfidf_index_from_counts(
    counts_by_document: list[Counter[str]],
) -> SparseTfidfIndex:
    if not counts_by_document:
        raise ValueError("至少需要一个文本段")
    document_frequency: Counter[str] = Counter()
    for counts in counts_by_document:
        document_frequency.update(counts.keys())
    return SparseTfidfIndex(
        document_count=len(counts_by_document),
        document_frequency=dict(document_frequency),
    )


def vectorize_sparse_tfidf(text: str, index: SparseTfidfIndex) -> dict[str, float]:
    return vectorize_sparse_tfidf_counts(Counter(tokenize(text)), index)


def vectorize_sparse_tfidf_counts(
    counts: Counter[str], index: SparseTfidfIndex
) -> dict[str, float]:
    total = sum(counts.values())
    if total == 0:
        return {}
    return {
        token: (count / total)
        * (math.log((index.document_count + 1) / (index.document_frequency.get(token, 0) + 1)) + 1)
        for token, count in counts.items()
    }


def cosine_similarity(left: dict[str, float], right: dict[str, float]) -> float:
    if not left or not right:
        return 0.0
    numerator = sum(weight * right.get(token, 0.0) for token, weight in left.items())
    left_length = math.sqrt(sum(weight**2 for weight in left.values()))
    right_length = math.sqrt(sum(weight**2 for weight in right.values()))
    return numerator / (left_length * right_length) if left_length and right_length else 0.0


def load_chunks(path: Path, chunk_size: int = 120) -> list[str]:
    """读取 UTF-8 TXT 文件后切段。"""
    return split_text(path.read_text(encoding="utf-8"), chunk_size=chunk_size)
