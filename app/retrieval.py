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


@dataclass(frozen=True)
class RetrievalOutcome:
    """检索结果及本次实际采用的检索路径。"""

    results: list[SearchResult]
    mode: str = "tfidf_local"
    rerank_applied: bool = False
    degraded_reason: str | None = None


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


def _tokens(text: str) -> list[str]:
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
        self.document_frequency: Counter[str] = Counter()
        self.chunk_counts = [Counter(_tokens(chunk)) for chunk in chunks]
        for counts in self.chunk_counts:
            self.document_frequency.update(counts.keys())

    def search(self, question: str, top_k: int = 3) -> list[SearchResult]:
        return self.retrieve(question, top_k=top_k).results

    def retrieve(self, question: str, top_k: int = 3) -> RetrievalOutcome:
        if top_k <= 0:
            raise ValueError("top_k 必须大于 0")
        query_counts = Counter(_tokens(question))
        query_vector = self._vector(query_counts)
        results: list[SearchResult] = []
        for position, (chunk, counts, source) in enumerate(
            zip(self.chunks, self.chunk_counts, self.sources), start=1
        ):
            score = _cosine_similarity(query_vector, self._vector(counts))
            results.append(SearchResult(text=chunk, score=score, position=position, source=source))
        ranked = sorted(results, key=lambda result: result.score, reverse=True)[:top_k]
        return RetrievalOutcome(results=ranked)

    def _vector(self, counts: Counter[str]) -> dict[str, float]:
        total = sum(counts.values())
        if total == 0:
            return {}
        document_count = len(self.chunks)
        return {
            token: (count / total)
            * (math.log((document_count + 1) / (self.document_frequency[token] + 1)) + 1)
            for token, count in counts.items()
        }


def _cosine_similarity(left: dict[str, float], right: dict[str, float]) -> float:
    if not left or not right:
        return 0.0
    numerator = sum(weight * right.get(token, 0.0) for token, weight in left.items())
    left_length = math.sqrt(sum(weight**2 for weight in left.values()))
    right_length = math.sqrt(sum(weight**2 for weight in right.values()))
    return numerator / (left_length * right_length) if left_length and right_length else 0.0


def load_chunks(path: Path, chunk_size: int = 120) -> list[str]:
    """读取 UTF-8 TXT 文件后切段。"""
    return split_text(path.read_text(encoding="utf-8"), chunk_size=chunk_size)
