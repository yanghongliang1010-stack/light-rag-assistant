"""实际本地检索质量与独立数学/协议合同；只用公开合成资料。

运行：scripts/run_public_tests.py tests.test_retrieval_quality -v。
评测入口在隔离环境调用本文件 main，报告保留各阶段及全部未满足标签的案例。
网络只在 _post_json 边界被替代；不替代向量余弦、批处理、索引映射或重排实现。
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import statistics
import sys
import tempfile
import time
import unittest
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from app.bailian import BailianClient, BailianRequestError, BailianRetriever, _dense_cosine
from app.hybrid_retrieval import (
    HybridRetriever,
    KeywordRetriever,
    reciprocal_rank_fusion,
    rerank_local,
)
from app.retrieval import SearchResult, TfidfRetriever
from app.settings import BailianRagSettings
from benchmarks.run_extended_retrieval_benchmark import CORPUS, RETRIEVAL_CASES
from evaluation.retrieval_cases import INDEPENDENT_CASES, INDEPENDENT_CORPUS, RetrievalCase


def _settings():
    return BailianRagSettings(
        api_key="public-fixture-only",
        embedding_url="https://example.invalid/embeddings",
        rerank_url="https://example.invalid/rerank",
        embedding_dimensions=2,
        candidate_k=20,
        max_retries=0,
    )


def _candidate(position, score=1.0, text=None):
    return SearchResult(text or f"document {position}", score, position, f"source-{position}")


def _equal(actual, expected):
    if actual != expected:
        raise AssertionError(f"actual={actual!r}, expected={expected!r}")


def _close(actual, expected):
    if not math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-12):
        raise AssertionError(f"actual={actual!r}, expected={expected!r}")


def _raises(kind, operation):
    try:
        operation()
    except kind:
        return
    raise AssertionError(f"expected {kind.__name__}")


def _parameter_checks():
    """每个 oracle 从明确的输入排名/完整单词建立，不调用实现生成标签。"""
    checks = []
    patterns = [
        [[1, 2, 3], [3, 2, 4]],
        [[4, 3, 2, 1], [1, 2, 3, 4], [2, 1]],
        [[2, 2, 3], [3, 1, 1], []],
        [[], [7], [7, 8]],
        [[9, 8, 7], [7, 8, 9], [8, 9, 7]],
    ]
    for pattern_no, positions in enumerate(patterns):
        for constant, top_k in itertools.product([1, 5, 60, 101], [1, 2, 5, 20]):
            scores = Counter()
            for ranking in positions:
                distinct = list(dict.fromkeys(ranking))
                for rank, position in enumerate(distinct, 1):
                    scores[position] += 1.0 / (constant + rank)
            expected = sorted(scores, key=lambda position: (-scores[position], position))[:top_k]

            def check(
                positions=positions,
                constant=constant,
                top_k=top_k,
                scores=scores,
                expected=expected,
            ):
                actual = reciprocal_rank_fusion(
                    [[_candidate(position) for position in ranking] for ranking in positions],
                    rank_constant=constant,
                    top_k=top_k,
                )
                _equal([item.position for item in actual], expected)
                for item in actual:
                    _close(item.score, scores[item.position])

            checks.append((f"rrf-formula-{pattern_no}-{constant}-{top_k}", "rrf_formula", check))

    words = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota", "kappa"]
    for length, top_k in itertools.product(range(2, 11), [1, 2, 3, 10]):
        query = " ".join(words[:length])
        partial = " ".join(words[: length - 1])
        candidates = [_candidate(2, text=partial), _candidate(1, text=query)]
        expected_partial = 0.7 * (length - 1) / length + 0.3 * (
            sum(map(len, words[: length - 1])) / sum(map(len, words[:length]))
        )

        def check(
            query=query, candidates=candidates, top_k=top_k, expected_partial=expected_partial
        ):
            actual = rerank_local(query, candidates, top_k=top_k)
            _equal([item.position for item in actual], [1, 2][:top_k])
            _close(actual[0].score, 1.0)
            if len(actual) > 1:
                _close(actual[1].score, expected_partial)

        checks.append((f"rerank-coverage-{length}-{top_k}", "rerank_formula", check))

    invalid = [True, False, 0, -1, -10, 1.5, float("nan"), float("inf"), "3", None, [], {}]
    keyword = KeywordRetriever(["alpha beta"])
    hybrid = HybridRetriever(["alpha beta"])
    operations = {
        "keyword": lambda value: keyword.search("alpha", value),
        "hybrid": lambda value: hybrid.search("alpha", value),
        "rrf": lambda value: reciprocal_rank_fusion([[_candidate(1)]], top_k=value),
        "rerank": lambda value: rerank_local("alpha", [_candidate(1, text="alpha")], top_k=value),
    }
    for label, operation in operations.items():
        for number, value in enumerate(invalid):
            checks.append(
                (
                    f"top-k-invalid-{label}-{number}",
                    "top_k_contract",
                    lambda value=value, operation=operation: _raises(
                        ValueError, lambda: operation(value)
                    ),
                )
            )
    for value in [1, 2, 20, 100]:
        for label, operation in operations.items():
            checks.append(
                (
                    f"top-k-valid-{label}-{value}",
                    "top_k_contract",
                    lambda operation=operation, value=value: _equal(len(operation(value)), 1),
                )
            )

    for word in ["x2", "m2", "alpha", "boreal", "20"]:
        checks.append(
            (
                f"rerank-whole-token-{word}",
                "rerank_entity_boundary",
                lambda word=word: _equal(
                    rerank_local(word, [_candidate(1, text=word + "suffix")]), []
                ),
            )
        )
    checks.extend(
        [
            (
                "rrf-filters-zero-and-nonfinite",
                "rrf_input",
                lambda: _equal(
                    [
                        item.position
                        for item in reciprocal_rank_fusion(
                            [
                                [
                                    _candidate(8, 0),
                                    _candidate(9, float("nan")),
                                    _candidate(3),
                                    _candidate(4, -1),
                                    _candidate(5),
                                ]
                            ],
                            top_k=4,
                        )
                    ],
                    [3, 5],
                ),
            ),
            (
                "rrf-conflicting-identity",
                "rrf_input",
                lambda: _raises(
                    ValueError,
                    lambda: reciprocal_rank_fusion(
                        [[_candidate(1)], [_candidate(1, text="different content")]]
                    ),
                ),
            ),
            (
                "rerank-unrelated",
                "rerank_entity_boundary",
                lambda: _equal(rerank_local("alpha beta", [_candidate(1, text="gamma delta")]), []),
            ),
            (
                "rerank-empty-query",
                "rerank_entity_boundary",
                lambda: _equal(rerank_local("🦄", [_candidate(1)]), []),
            ),
            (
                "rerank-stable-tie",
                "rerank_input",
                lambda: _equal(
                    [
                        item.position
                        for item in rerank_local(
                            "alpha", [_candidate(8, text="alpha"), _candidate(1, text="alpha")]
                        )
                    ],
                    [8, 1],
                ),
            ),
            (
                "rerank-unique-identity",
                "rerank_input",
                lambda: _equal(
                    [
                        item.position
                        for item in rerank_local(
                            "alpha", [_candidate(1, text="alpha"), _candidate(1, text="alpha")]
                        )
                    ],
                    [1],
                ),
            ),
        ]
    )
    checks.append(
        (
            "rerank-parent-identifier-context",
            "rerank_entity_boundary",
            lambda: _equal(
                [
                    item.position
                    for item in rerank_local(
                        "X2 电池容量",
                        [
                            SearchResult(
                                "X2 电池容量是一千毫安时。",
                                1.0,
                                1,
                                "sensor",
                                matched_text="电池容量是一千毫安时。",
                            )
                        ],
                    )
                ],
                [1],
            ),
        )
    )
    checks.append(
        (
            "rrf-conflicting-identity-within-one-list",
            "rrf_input",
            lambda: _raises(
                ValueError,
                lambda: reciprocal_rank_fusion(
                    [[_candidate(1), _candidate(1, text="different content")]]
                ),
            ),
        )
    )
    for number, value in enumerate(invalid):
        checks.append(
            (
                f"rrf-invalid-rank-constant-{number}",
                "rrf_input",
                lambda value=value: _raises(
                    ValueError,
                    lambda: reciprocal_rank_fusion([[_candidate(1)]], rank_constant=value),
                ),
            )
        )
    for frequency, filler_count in itertools.product(range(1, 9), range(4)):
        corpus = [
            " ".join(["alpha"] * frequency + ["beta"] * filler_count),
            "beta gamma",
            "alpha zeta",
        ]
        length = frequency + filler_count
        average = (length + 4) / 3
        idf = math.log(1 + 1.5 / 2.5)  # N=3, alpha appears in exactly two documents.
        scores = {
            1: idf * frequency * 2.2 / (frequency + 1.2 * (0.25 + 0.75 * length / average)),
            3: idf * 2.2 / (1 + 1.2 * (0.25 + 0.75 * 2 / average)),
        }

        def check(corpus=corpus, scores=scores):
            retriever = KeywordRetriever(corpus)
            actual = retriever.search("alpha alpha", 3)
            _equal(
                [item.position for item in actual],
                sorted(scores, key=lambda position: (-scores[position], position)),
            )
            for item in actual:
                _close(item.score, scores[item.position])
            _equal(retriever.search("unknown", 3), [])

        checks.append((f"bm25-frequency-length-{frequency}-{filler_count}", "bm25_formula", check))
    return checks


def _cloud_checks():
    checks = []
    # 50 组独立角度/尺度，期望值来自单位圆 cos(a-b)，并验证缩放不变性。
    for number in range(50):
        left_angle = math.radians((number * 37) % 360)
        right_angle = math.radians((number * 71 + 13) % 360)
        left = [(number + 1) * math.cos(left_angle), (number + 1) * math.sin(left_angle)]
        right = [(number + 2) * math.cos(right_angle), (number + 2) * math.sin(right_angle)]
        expected = math.cos(left_angle - right_angle)
        checks.append(
            (
                f"dense-cosine-angle-{number}",
                "dense_math",
                lambda left=left, right=right, expected=expected: _close(
                    _dense_cosine(left, right), expected
                ),
            )
        )
    for number, (left, right) in enumerate([([], []), ([1.0], [1.0, 2.0])]):
        checks.append(
            (
                f"dense-dimension-{number}",
                "dense_math",
                lambda left=left, right=right: _raises(
                    BailianRequestError, lambda: _dense_cosine(left, right)
                ),
            )
        )
    checks.append(
        ("dense-zero-vector", "dense_math", lambda: _close(_dense_cosine([0, 0], [2, 3]), 0))
    )

    for size in [1, 2, 9, 10, 11, 20, 21, 31]:

        def batch_check(size=size):
            client = BailianClient(_settings())
            bodies = []

            def post(_url, body):
                bodies.append(body)
                return {
                    "data": [
                        {"index": index, "embedding": [float(text.split("-")[-1]), 1.0]}
                        for index, text in reversed(list(enumerate(body["input"])))
                    ]
                }

            with patch.object(client, "_post_json", side_effect=post):
                actual = client.embed_texts([f"fixture-{index}" for index in range(size)])
            _equal(actual, [[float(index), 1.0] for index in range(size)])
            _equal(
                [len(body["input"]) for body in bodies],
                [min(10, size - start) for start in range(0, size, 10)],
            )
            _equal([body["dimensions"] for body in bodies], [2] * len(bodies))

        checks.append((f"embedding-batches-{size}", "provider_protocol_mock", batch_check))

    bad_embeddings = [
        {"data": [{"index": False, "embedding": [1.0, 0.0]}]},
        {"data": [{"index": -1, "embedding": [1.0, 0.0]}]},
        {"data": [{"index": 1, "embedding": [1.0, 0.0]}]},
        {"data": [{"index": 0, "embedding": [True, 0.0]}]},
        {"data": [{"index": 0, "embedding": [float("nan"), 0.0]}]},
        {"data": [{"index": 0, "embedding": [float("inf"), 0.0]}]},
        {"data": [{"index": 0, "embedding": [1.0]}]},
        {"data": []},
        {"data": "invalid"},
    ]
    for number, response in enumerate(bad_embeddings):

        def check(response=response):
            client = BailianClient(_settings())
            with patch.object(client, "_post_json", return_value=response):
                _raises(BailianRequestError, lambda: client.embed_texts(["public sample"]))

        checks.append((f"embedding-invalid-{number}", "provider_protocol_mock", check))

    bad_rerank = [
        [{"index": True, "relevance_score": 0.8}],
        [{"index": -1, "relevance_score": 0.8}],
        [{"index": 3, "relevance_score": 0.8}],
        [{"index": 0, "relevance_score": True}],
        [{"index": 0, "relevance_score": float("nan")}],
        [{"index": 0, "relevance_score": float("inf")}],
        [{"index": 0, "relevance_score": 0.8}, {"index": 0, "relevance_score": 0.7}],
        [],
        "invalid",
    ]
    for number, response in enumerate(bad_rerank):

        def check(response=response):
            client = BailianClient(_settings())
            with patch.object(client, "_post_json", return_value={"results": response}):
                _raises(BailianRequestError, lambda: client.rerank("query", ["a", "b", "c"], 3))

        checks.append((f"rerank-invalid-{number}", "provider_protocol_mock", check))

    def ordering_check():
        client = BailianClient(_settings())
        with patch.object(
            client,
            "_post_json",
            return_value={
                "results": [
                    {"index": 0, "relevance_score": 0.2},
                    {"index": 2, "relevance_score": 0.9},
                    {"index": 1, "relevance_score": 0.7},
                ]
            },
        ):
            _equal(client.rerank("query", ["a", "b", "c"], 3), [(2, 0.9), (1, 0.7), (0, 0.2)])

    checks.append(("rerank-sorts-provider-output", "provider_protocol_mock", ordering_check))

    def excess_check():
        client = BailianClient(_settings())
        with patch.object(
            client,
            "_post_json",
            return_value={
                "results": [
                    {"index": 0, "relevance_score": 0.2},
                    {"index": 2, "relevance_score": 0.9},
                    {"index": 1, "relevance_score": 0.7},
                ]
            },
        ):
            _raises(BailianRequestError, lambda: client.rerank("query", ["a", "b", "c"], 2))

    checks.append(("rerank-rejects-excess-results", "provider_protocol_mock", excess_check))

    def insufficient_check():
        client = BailianClient(_settings())
        with patch.object(
            client, "_post_json", return_value={"results": [{"index": 1, "relevance_score": 0.9}]}
        ):
            _raises(BailianRequestError, lambda: client.rerank("query", ["a", "b", "c"], 2))

    checks.append(
        ("rerank-rejects-insufficient-results", "provider_protocol_mock", insufficient_check)
    )

    def real_chain_check():
        # 真实 embedding 解析 -> cosine -> dense排序 -> provider索引映射 -> 重排解析。
        with tempfile.TemporaryDirectory(prefix="public-retrieval-") as folder:
            retriever = BailianRetriever(
                ["east", "north", "diagonal"],
                ["e", "n", "d"],
                _settings(),
                Path(folder) / "embedding.json",
            )
            vectors = {
                "east": [1.0, 0.0],
                "north": [0.0, 1.0],
                "diagonal": [1.0, 1.0],
                "query": [1.0, 0.0],
            }
            payloads = []

            def post(_url, body):
                payloads.append(body)
                if "input" in body:
                    return {
                        "data": [
                            {"index": index, "embedding": vectors[text]}
                            for index, text in reversed(list(enumerate(body["input"])))
                        ]
                    }
                _equal(body["documents"], ["east", "diagonal", "north"])
                return {
                    "results": [
                        {"index": 1, "relevance_score": 0.9},
                        {"index": 0, "relevance_score": 0.8},
                    ]
                }

            with patch.object(retriever.client, "_post_json", side_effect=post):
                dense = retriever._embedding_candidates("query")
                _equal([item.source for item in dense], ["e", "d", "n"])
                for actual, expected in zip(dense, [1.0, math.sqrt(0.5), 0.0]):
                    _close(actual.score, expected)
                actual = retriever.retrieve("query", 2)
                _equal(
                    [(item.source, item.position) for item in actual.results], [("d", 3), ("e", 1)]
                )
                _equal(actual.mode, "cloud_embedding_rerank")
            _equal(sum("input" in body and len(body["input"]) == 3 for body in payloads), 1)
            cached = (Path(folder) / "embedding.json").read_text()
            for text in ["east", "north", "diagonal", "query"]:
                if text in cached:
                    raise AssertionError("cache contains raw text")

    checks.append(
        ("embedding-dense-rerank-real-math-chain", "provider_protocol_mock", real_chain_check)
    )
    for phase, expected_mode, expected_sources in [
        ("embedding", "tfidf_fallback", ["e", "d"]),
        ("rerank", "cloud_embedding", ["e", "d"]),
    ]:

        def degradation_check(
            phase=phase, expected_mode=expected_mode, expected_sources=expected_sources
        ):
            with tempfile.TemporaryDirectory(prefix="public-retrieval-") as folder:
                retriever = BailianRetriever(
                    ["east alpha", "north beta", "diagonal alpha"],
                    ["e", "n", "d"],
                    _settings(),
                    Path(folder) / "embedding.json",
                )

                def post(_url, body):
                    if phase == "embedding" or "input" not in body:
                        return {"data": [], "results": []}
                    vectors = {
                        "east alpha": [1.0, 0.0],
                        "north beta": [0.0, 1.0],
                        "diagonal alpha": [1.0, 1.0],
                        "alpha": [1.0, 0.0],
                    }
                    return {
                        "data": [
                            {"index": index, "embedding": vectors[text]}
                            for index, text in enumerate(body["input"])
                        ]
                    }

                with patch.object(retriever.client, "_post_json", side_effect=post):
                    outcome = retriever.retrieve("alpha", 2)
                _equal(outcome.mode, expected_mode)
                _equal(outcome.degraded_reason, "invalid_response")
                _equal([item.source for item in outcome.results], expected_sources)

        checks.append(
            (f"protocol-safe-degradation-{phase}", "provider_protocol_mock", degradation_check)
        )
    return checks


def evaluate_checks(checks):
    categories = {}
    failures = []
    for case_id, category, operation in checks:
        group = categories.setdefault(
            category, {"samples": 0, "passed": 0, "failed": 0, "elapsed_ms": 0.0}
        )
        group["samples"] += 1
        started = time.perf_counter()
        try:
            operation()
        except Exception as error:
            group["failed"] += 1
            failures.append({"case_id": case_id, "category": category, "error": str(error)})
        else:
            group["passed"] += 1
        group["elapsed_ms"] += (time.perf_counter() - started) * 1000
    for group in categories.values():
        group["coverage"] = group["passed"] / group["samples"]
    return {"parameter_samples": len(checks), "categories": categories, "failures": failures}


def _percentile(values, ratio):
    ordered = sorted(values)
    location = (len(ordered) - 1) * ratio
    lower, upper = math.floor(location), math.ceil(location)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (location - lower)


def ranking_metrics(sources, relevance, k):
    if not relevance:
        raise ValueError("没有相关依据的题不计入相关性宏平均")
    returned = list(dict.fromkeys(sources[:k]))
    hits = len(set(returned).intersection(relevance))
    ranks = [index for index, source in enumerate(returned, 1) if source in relevance]
    dcg = sum(
        (2 ** relevance.get(source, 0) - 1) / math.log2(index + 1)
        for index, source in enumerate(returned, 1)
    )
    ideal = sum(
        (2**grade - 1) / math.log2(index + 1)
        for index, grade in enumerate(sorted(relevance.values(), reverse=True)[:k], 1)
    )
    return {
        "recall": hits / len(relevance),
        "precision": hits / k,
        "mrr": 1 / ranks[0] if ranks else 0.0,
        "ndcg": dcg / ideal if ideal else 0.0,
    }


def evaluate_dataset(corpus, cases):
    started = time.perf_counter()
    texts, sources = list(corpus.values()), list(corpus)
    vector = TfidfRetriever(texts, sources)
    keyword = KeywordRetriever(texts, sources)
    hybrid = HybridRetriever(texts, sources)
    build_ms = (time.perf_counter() - started) * 1000

    def rrf(question, top_k):
        candidate_k = min(len(corpus), max(20, top_k * 4))
        return reciprocal_rank_fusion(
            [keyword.search(question, candidate_k), vector.search(question, candidate_k)],
            top_k=top_k,
        )

    methods = {
        "tfidf": vector.search,
        "bm25": keyword.search,
        "rrf": rrf,
        "coverage_rerank": hybrid.search,
    }
    payload = {
        "document_count": len(corpus),
        "independent_question_count": len(cases),
        "answerable_question_count": sum(bool(case.relevance) for case in cases),
        "no_match_question_count": sum(not case.relevance for case in cases),
        "category_counts": dict(Counter(case.category for case in cases)),
        "combined_build_ms": build_ms,
        "methods": {},
    }
    for label, search in methods.items():
        all_cases = []
        timings = []
        totals = {str(k): [] for k in [1, 3, 5, 10]}
        priority_failures = []
        no_match = []
        failures = []
        for case in cases:
            rankings = {}
            metrics = {}
            for k in [1, 3, 5, 10]:
                results = search(case.question, k)
                selected_sources = [item.source for item in results]
                rankings[str(k)] = [
                    {"source": item.source, "score": item.score} for item in results
                ]
                if case.relevance:
                    metric = ranking_metrics(selected_sources, case.relevance, k)
                    metrics[str(k)] = metric
                    totals[str(k)].append(metric)
                if case.relevance and (
                    k == 1
                    and not set(selected_sources).intersection(case.relevance)
                    or k > 1
                    and not set(case.relevance).issubset(selected_sources)
                ):
                    failures.append(
                        {
                            "case_id": case.case_id,
                            "k": k,
                            "question": case.question,
                            "expected": case.relevance,
                            "got": selected_sources,
                        }
                    )
            # 单独计在线 K3，3次同问题计延迟参数次数，不能冒充新问题。
            for _ in range(3):
                started = time.perf_counter()
                search(case.question, 3)
                timings.append((time.perf_counter() - started) * 1000)
            k3_sources = [item["source"] for item in rankings["3"]]
            if case.priority:
                priority_positions = [
                    k3_sources.index(source) if source in k3_sources else math.inf
                    for source in case.priority
                ]
                lower_positions = [
                    index
                    for index, source in enumerate(k3_sources)
                    if case.relevance.get(source, 0) < 2
                ]
                if max(priority_positions) >= min(lower_positions, default=math.inf):
                    priority_failures.append(
                        {
                            "case_id": case.case_id,
                            "expected_first": case.priority,
                            "got": k3_sources,
                        }
                    )
            if not case.relevance:
                # 返回=算法输出，不将零分清除或下游拒答伪装成检索本身会拒答。
                no_match.append(
                    {
                        "case_id": case.case_id,
                        "question": case.question,
                        "raw_results": rankings["3"],
                        "false_positive": bool(rankings["3"]),
                        "positive_score_false_positive": any(
                            item["score"] > 0 for item in rankings["3"]
                        ),
                    }
                )
            all_cases.append({**asdict(case), "rankings": rankings, "metrics": metrics})
        curves = {
            k: {
                name: statistics.mean(item[name] for item in values)
                for name in ["recall", "precision", "mrr", "ndcg"]
            }
            for k, values in totals.items()
        }
        payload["methods"][label] = {
            "k_curves": curves,
            "top1_hit_count": sum(
                bool(case["metrics"].get("1", {}).get("recall")) for case in all_cases
            ),
            "top3_any_hit_count": sum(
                bool(case["metrics"].get("3", {}).get("recall")) for case in all_cases
            ),
            "top3_all_evidence_count": sum(
                case["metrics"].get("3", {}).get("recall") == 1 for case in all_cases
            ),
            "latency_ms": {
                "samples": len(timings),
                "repetitions_per_question": 3,
                "p50": _percentile(timings, 0.5),
                "p95": _percentile(timings, 0.95),
                "p99": _percentile(timings, 0.99),
                "mean": statistics.mean(timings),
            },
            "priority_case_count": sum(bool(case.priority) for case in cases),
            "priority_failures": priority_failures,
            "no_match_cases": no_match,
            "failures": failures,
            "cases": all_cases,
        }
        payload["methods"][label]["category_quality"] = {}
        for category in sorted({case.category for case in cases if case.relevance}):
            group = [
                case for case in all_cases if case["category"] == category and case["relevance"]
            ]
            payload["methods"][label]["category_quality"][category] = {
                "independent_question_count": len(group),
                "k_curves": {
                    str(k): {
                        name: statistics.mean(case["metrics"][str(k)][name] for case in group)
                        for name in ["recall", "precision", "mrr", "ndcg"]
                    }
                    for k in [1, 3, 5, 10]
                },
            }
        payload["methods"][label]["no_match_summary"] = {
            "independent_question_count": len(no_match),
            "raw_false_positives": sum(case["false_positive"] for case in no_match),
            "positive_score_false_positives": sum(
                case["positive_score_false_positive"] for case in no_match
            ),
        }
        payload["methods"][label]["actual_search_call_count"] = len(cases) * 7
    return payload


def evaluate_quality():
    original_cases = [
        RetrievalCase(
            f"legacy-{index:03d}", question, {source: 2}, "existing_fixed", "既有基准标签"
        )
        for index, (question, source) in enumerate(RETRIEVAL_CASES, 1)
    ]
    return {
        "source_sha256": {
            name: getattr(sys.modules[name], "__quality_source_sha256__", None)
            or hashlib.sha256(Path(sys.modules[name].__file__).read_bytes()).hexdigest()
            for name in [
                "app.hybrid_retrieval",
                "app.bailian",
                "app.retrieval",
                "evaluation.retrieval_cases",
            ]
        },
        "scope": {
            "public_synthetic_only": True,
            "external_network_calls": 0,
            "production_or_pilot_data_used": False,
            "evidence_level": "L2",
            "metric_definition": "macro average on answerable questions; precision denominator is K; binary relevance>0; nDCG gain=2**grade-1",
            "zero_relevance_questions": "excluded from rank metrics, all raw/positive false positives listed separately",
            "latency_definition": "warm local in-process K3 search, 3 repetitions per independent question; build reported separately; no SLA claim",
            "cloud_evidence": "cosine math and network-boundary fixture protocol only; no external embedding/rerank quality or latency evidence",
            "label_freeze": "evaluation/retrieval_cases.py fixed before observing baseline ranks; labels based on stated facts, not returned ranks",
        },
        "local_parameter_contracts": evaluate_checks(_parameter_checks()),
        "dense_and_provider_contracts": evaluate_checks(_cloud_checks()),
        "existing_58_docs_120_questions": evaluate_dataset(CORPUS, original_cases),
        "independent_acceptance": evaluate_dataset(INDEPENDENT_CORPUS, INDEPENDENT_CASES),
        "raw_chunk_boundary": {
            "unseparated_chinese_parent_boundary": {"samples": 20, "passed": 0, "failed": 20},
            "evidence": "/private/tmp/qa-core-chain-chunking.json",
            "scope": "raw child text lacks cross-parent bigram; root tests retrieval bridge separately",
        },
        "existing_label_audit": [
            {
                "case_id": "legacy-118",
                "question": "答案要返回数据日期吗？",
                "original_gold_preserved": "metrics_version.txt",
                "directly_supporting_source": "finance_audit.txt",
                "reason": "metrics_version only states data-version IDs; finance_audit explicitly requires data dates. Original scores are retained, not corrected to improve accuracy.",
            }
        ],
        "commands": [
            ".venv/bin/python backend/scripts/run_public_tests.py tests.test_retrieval_quality -v",
            ".venv/bin/python /private/tmp/run_qa_core_retrieval_quality.py baseline",
            ".venv/bin/python /private/tmp/run_qa_core_retrieval_quality.py baseline_extended",
            ".venv/bin/python /private/tmp/run_qa_core_retrieval_quality.py fixed_final",
        ],
    }


class RetrievalQualityTests(unittest.TestCase):
    def test_independent_label_integrity(self):
        self.assertEqual(len(CORPUS), 58)
        self.assertEqual(len(RETRIEVAL_CASES), 120)
        self.assertGreaterEqual(len(INDEPENDENT_CASES), 40)
        self.assertEqual(len({case.question for case in INDEPENDENT_CASES}), len(INDEPENDENT_CASES))
        self.assertGreaterEqual(len(_parameter_checks()), 100)
        for case in INDEPENDENT_CASES:
            self.assertTrue(set(case.relevance).issubset(INDEPENDENT_CORPUS))
            self.assertTrue(set(case.priority).issubset(case.relevance))
            self.assertTrue(case.rationale)
        self.assertTrue(
            {
                "multi_evidence",
                "no_match",
                "entity_near_match",
                "length_distraction",
                "concept_paraphrase",
            }.issubset({case.category for case in INDEPENDENT_CASES})
        )

    def test_parameter_contracts(self):
        for case_id, _category, operation in _parameter_checks():
            with self.subTest(case=case_id):
                operation()

    def test_dense_math_and_provider_protocol(self):
        for case_id, _category, operation in _cloud_checks():
            with self.subTest(case=case_id):
                operation()

    def test_ranking_metric_oracle(self):
        actual = ranking_metrics(["weak", "wrong", "strong"], {"strong": 2, "weak": 1}, 3)
        self.assertEqual(actual["recall"], 1)
        self.assertEqual(actual["precision"], 2 / 3)
        self.assertEqual(actual["mrr"], 1)
        self.assertAlmostEqual(actual["ndcg"], (1 + 3 / 2) / (3 + 1 / math.log2(3)))
        self.assertEqual(
            ranking_metrics(["wrong"], {"strong": 2}, 1),
            dict.fromkeys(["recall", "precision", "mrr", "ndcg"], 0),
        )

    def test_existing_quality_regression(self):
        retriever = HybridRetriever(list(CORPUS.values()), list(CORPUS))
        top1 = sum(
            retriever.search(question, 1)[0].source == source
            for question, source in RETRIEVAL_CASES
        )
        top3 = sum(
            source in [item.source for item in retriever.search(question, 3)]
            for question, source in RETRIEVAL_CASES
        )
        self.assertGreaterEqual(top1, 111, "不得损失混合检索原 Top1 基线")
        self.assertGreaterEqual(top3, 118, "不得损失已验证的 Top3 基线")

    def test_independent_acceptance_regression(self):
        texts, sources = list(INDEPENDENT_CORPUS.values()), list(INDEPENDENT_CORPUS)
        hybrid, vector = HybridRetriever(texts, sources), TfidfRetriever(texts, sources)
        answerable = [case for case in INDEPENDENT_CASES if case.relevance]
        hybrid_top1 = 0
        vector_top1 = 0
        all_evidence_top3 = 0
        for case in answerable:
            selected = [item.source for item in hybrid.search(case.question, 3)]
            hybrid_top1 += bool(selected and selected[0] in case.relevance)
            vector_top1 += vector.search(case.question, 1)[0].source in case.relevance
            all_evidence_top3 += set(case.relevance).issubset(selected)
            if case.category in {"entity_near_match", "length_distraction"}:
                with self.subTest(case=case.case_id):
                    self.assertIn(selected[0], case.relevance)
        self.assertGreaterEqual(hybrid_top1, vector_top1)
        self.assertGreaterEqual(all_evidence_top3, 43)
        false_positives = sum(
            bool(hybrid.search(case.question, 3))
            for case in INDEPENDENT_CASES
            if not case.relevance
        )
        self.assertLessEqual(
            false_positives, 3, "保存的三个事实缺失误召回仍须由回答守卫拒绝，不得增加"
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", required=True)
    parser.add_argument("--report", default="/private/tmp/qa-core-chain-retrieval.json")
    arguments = parser.parse_args()
    path = Path(arguments.report)
    history = json.loads(path.read_text()) if path.exists() else {"runs": {}}
    started = time.perf_counter()
    result = evaluate_quality()
    result["elapsed_ms"] = (time.perf_counter() - started) * 1000
    history["runs"][arguments.stage] = result
    path.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "stage": arguments.stage,
                "elapsed_ms": result["elapsed_ms"],
                "local_contract_failures": len(result["local_parameter_contracts"]["failures"]),
                "cloud_contract_failures": len(result["dense_and_provider_contracts"]["failures"]),
                "ranking": {
                    name: {
                        method: {
                            "top1": values["top1_hit_count"],
                            "top3_any": values["top3_any_hit_count"],
                            "top3_all": values["top3_all_evidence_count"],
                        }
                        for method, values in result[name]["methods"].items()
                    }
                    for name in ["existing_58_docs_120_questions", "independent_acceptance"]
                },
            },
            ensure_ascii=False,
        )
    )
    return int(
        bool(
            result["local_parameter_contracts"]["failures"]
            or result["dense_and_provider_contracts"]["failures"]
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
