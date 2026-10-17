"""纯本地 BM25、RRF 与可解释重排；不加载模型或发起外部调用。"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import replace

from app.retrieval import RetrievalOutcome, SearchResult, TfidfRetriever, tokenize


def validate_top_k(top_k: int) -> None:
    if type(top_k) is not int or top_k <= 0:
        raise ValueError("top_k 必须是正整数")


class KeywordRetriever:
    """BM25 词项召回，与 TF-IDF 余弦使用相同的本地分词合同。"""

    def __init__(self, chunks: list[str], sources: list[str] | None = None) -> None:
        if not chunks:
            raise ValueError("至少需要一个文本段")
        self.chunks = list(chunks)
        self.sources = list(sources) if sources is not None else ["未知文档"] * len(chunks)
        if len(self.sources) != len(chunks):
            raise ValueError("sources 的数量必须与文本段数量相同")
        self.counts = [Counter(tokenize(chunk)) for chunk in chunks]
        self.lengths = [sum(counts.values()) for counts in self.counts]
        self.average_length = sum(self.lengths) / len(chunks) or 1.0
        self.frequency: Counter[str] = Counter()
        for counts in self.counts:
            self.frequency.update(counts.keys())

    def search(self, question: str, top_k: int = 3) -> list[SearchResult]:
        validate_top_k(top_k)
        tokens = set(tokenize(question))
        results: list[SearchResult] = []
        for position, (chunk, counts, length, source) in enumerate(
            zip(self.chunks, self.counts, self.lengths, self.sources), start=1
        ):
            score = 0.0
            for token in tokens:
                frequency = counts[token]
                if frequency:
                    idf = math.log(
                        1
                        + (len(self.chunks) - self.frequency[token] + 0.5)
                        / (self.frequency[token] + 0.5)
                    )
                    score += (
                        idf
                        * frequency
                        * 2.2
                        / (frequency + 1.2 * (0.25 + 0.75 * length / self.average_length))
                    )
            if score > 0:
                results.append(SearchResult(chunk, score, position, source))
        return sorted(results, key=lambda item: (-item.score, item.position))[:top_k]


def reciprocal_rank_fusion(
    rankings: list[list[SearchResult]], *, top_k: int = 3, rank_constant: int = 60
) -> list[SearchResult]:
    """按 Σ 1/(c+rank) 融合；每个输入列表内重复 ID 不增加权重。"""
    validate_top_k(top_k)
    if type(rank_constant) is not int or rank_constant <= 0:
        raise ValueError("rank_constant 必须是正整数")
    scores: dict[int, float] = {}
    representatives: dict[int, SearchResult] = {}
    for ranking in rankings:
        seen: set[int] = set()
        rank = 0
        for item in ranking:
            if not math.isfinite(item.score) or item.score <= 0:
                continue
            if item.position in representatives and (
                representatives[item.position].text != item.text
                or representatives[item.position].source != item.source
            ):
                raise ValueError("相同候选编号对应了不同内容")
            if item.position in seen:
                continue
            seen.add(item.position)
            rank += 1
            representatives[item.position] = item
            scores[item.position] = scores.get(item.position, 0.0) + 1 / (rank_constant + rank)
    ordered = sorted(scores, key=lambda position: (-scores[position], position))[:top_k]
    return [replace(representatives[position], score=scores[position]) for position in ordered]


def rerank_local(
    question: str, candidates: list[SearchResult], *, top_k: int = 3
) -> list[SearchResult]:
    """词项覆盖重排：奖励完整查询实体/连续短语，保留 RRF 次序作并列依据。

    这是可解释的本地规则，不是 Cross-Encoder 语义重排模型。
    """
    validate_top_k(top_k)
    query_tokens = set(tokenize(question))
    if not query_tokens:
        return []
    phrases = re.findall(r"[\u4e00-\u9fff]{2,}|[a-z0-9_]+", question.lower())
    # 型号必须完整匹配，X2 的规则不能由 X20 的正文提供。
    # 多型号问题保留包含任一被问型号的候选，供上层组合多个依据。
    identifiers = {
        token
        for token in query_tokens
        if re.fullmatch(r"[a-z0-9_]+", token)
        and re.search(r"[a-z]", token)
        and re.search(r"[0-9]", token)
    }
    scored: list[SearchResult] = []
    seen: dict[int, SearchResult] = {}
    for item in candidates:
        previous = seen.get(item.position)
        if previous is not None:
            if previous.text != item.text or previous.source != item.source:
                raise ValueError("相同候选编号对应了不同内容")
            continue
        seen[item.position] = item
        text = (item.matched_text or item.text).lower()
        text_tokens = set(tokenize(text))
        matched = query_tokens.intersection(text_tokens)
        context_tokens = text_tokens if item.matched_text is None else set(tokenize(item.text))
        if not matched or identifiers and not identifiers.intersection(context_tokens):
            continue
        overlap = len(matched) / len(query_tokens)
        phrase_coverage = sum(
            len(phrase)
            for phrase in phrases
            if (phrase in text_tokens if re.fullmatch(r"[a-z0-9_]+", phrase) else phrase in text)
        ) / max(1, sum(map(len, phrases)))
        scored.append(replace(item, score=0.7 * overlap + 0.3 * phrase_coverage))
    return sorted(scored, key=lambda item: item.score, reverse=True)[:top_k]


class HybridRetriever:
    """候选召回 → RRF → 本地覆盖重排；所有结果 ID 绑定同一语料。"""

    def __init__(self, chunks: list[str], sources: list[str] | None = None) -> None:
        self.vector = TfidfRetriever(chunks, sources=sources)
        self.keyword = KeywordRetriever(chunks, sources=sources)
        self.corpus_size = len(chunks)

    def search(self, question: str, top_k: int = 3) -> list[SearchResult]:
        return self.retrieve(question, top_k=top_k).results

    def retrieve(self, question: str, top_k: int = 3) -> RetrievalOutcome:
        validate_top_k(top_k)
        candidate_k = min(self.corpus_size, max(20, top_k * 4))
        fused = reciprocal_rank_fusion(
            [
                self.keyword.search(question, candidate_k),
                self.vector.search(question, candidate_k),
            ],
            top_k=candidate_k,
        )
        return RetrievalOutcome(
            rerank_local(question, fused, top_k=top_k),
            mode="local_bm25_tfidf_rrf_coverage_rerank_v1",
            rerank_applied=True,
        )
