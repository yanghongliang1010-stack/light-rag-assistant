# =============================================================================
# QA Core 模块说明：backend/benchmarks/run_cloud_benchmark.py
# 模块职责：执行固定公开样本的性能或稳定性回归。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""百炼真实模型固定样本评测；必须显式确认后才会产生云端调用。"""

from __future__ import annotations

import hashlib
import json
import os
import statistics
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.bailian import BailianRetriever
from app.settings import get_bailian_rag_settings
from benchmarks.run_benchmark import CORPUS, RETRIEVAL_CASES, percentile

RESULT_PATH = ROOT / "benchmarks" / "results" / "cloud_latest.json"


def dataset_sha256() -> str:
    payload = {"corpus": CORPUS, "retrieval_cases": RETRIEVAL_CASES}
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def main() -> None:
    if os.getenv("RUN_BAILIAN_BENCHMARK") != "1":
        raise SystemExit(
            "该脚本会调用真实百炼接口。确认免费额度后，请使用 RUN_BAILIAN_BENCHMARK=1 再运行。"
        )
    settings = get_bailian_rag_settings()
    if settings is None:
        raise SystemExit("尚未配置百炼。")

    with tempfile.TemporaryDirectory(prefix="nes-ai-qa-cloud-benchmark-") as directory:
        retriever = BailianRetriever(
            list(CORPUS.values()),
            list(CORPUS.keys()),
            settings,
            Path(directory) / "bailian_embeddings.json",
        )
        index_started = time.perf_counter()
        indexed_document_count = retriever.prepare_index()
        index_latency_ms = (time.perf_counter() - index_started) * 1000

        top1_hits = 0
        top3_hits = 0
        reciprocal_ranks: list[float] = []
        latencies_ms: list[float] = []
        modes: Counter[str] = Counter()
        case_results: list[dict[str, object]] = []

        for case_id, (question, expected_source) in enumerate(RETRIEVAL_CASES, start=1):
            started = time.perf_counter()
            outcome = retriever.retrieve(question, top_k=3)
            latency_ms = (time.perf_counter() - started) * 1000
            latencies_ms.append(latency_ms)
            modes[outcome.mode] += 1
            if outcome.mode != "cloud_embedding_rerank":
                raise SystemExit(
                    f"第 {sum(modes.values())} 条发生降级（{outcome.mode}/{outcome.degraded_reason}），未写入云端指标。"
                )
            sources = [result.source for result in outcome.results]
            top1_hit = bool(sources) and sources[0] == expected_source
            top3_hit = expected_source in sources
            rank = sources.index(expected_source) + 1 if top3_hit else None
            reciprocal_rank = 1 / rank if rank else 0.0
            top1_hits += int(top1_hit)
            top3_hits += int(top3_hit)
            reciprocal_ranks.append(reciprocal_rank)
            case_results.append(
                {
                    "case_id": case_id,
                    "question": question,
                    "expected_source": expected_source,
                    "returned_sources": sources,
                    "expected_rank": rank,
                    "hit_at_1": top1_hit,
                    "hit_at_3": top3_hit,
                    "reciprocal_rank_at_3": round(reciprocal_rank, 4),
                    "latency_ms": round(latency_ms, 2),
                    "retrieval_mode": outcome.mode,
                    "rerank_applied": outcome.rerank_applied,
                    "degraded_reason": outcome.degraded_reason,
                }
            )

    count = len(RETRIEVAL_CASES)
    effective_candidate_k = min(settings.candidate_k, len(CORPUS))
    result = {
        "benchmark_type": "bailian_fixed_annotated_retrieval_benchmark",
        "benchmark_version": 2,
        "measured_at": datetime.now(timezone.utc).isoformat(),
        "dataset_sha256": dataset_sha256(),
        "sample_count": count,
        "corpus_document_count": len(CORPUS),
        "embedding_model": settings.embedding_model,
        "embedding_dimensions": settings.embedding_dimensions,
        "rerank_model": settings.rerank_model,
        "corpus_chunk_count": len(CORPUS),
        "requested_candidate_k": settings.candidate_k,
        "effective_candidate_k": effective_candidate_k,
        "relevance_definition": "每条问题人工标注 1 个相关来源文档；指标按文档级来源排名计算。",
        "offline_indexing": {
            "document_count": indexed_document_count,
            "cache_state": "forced_cold",
            "latency_ms": round(index_latency_ms, 2),
        },
        "online_retrieval": {
            "latency_sample_count": count,
            "latency_scope": "单轮查询向量化、内存余弦召回与云端重排；不含离线索引和答案生成。",
            "hit_at_1": round(top1_hits / count, 4),
            "hit_at_3": round(top3_hits / count, 4),
            "mrr_at_3": round(statistics.mean(reciprocal_ranks), 4),
            "latency_ms": {
                "mean": round(statistics.mean(latencies_ms), 2),
                "p95": round(percentile(latencies_ms, 0.95), 2),
            },
        },
        "retrieval_modes": dict(modes),
        "cases": case_results,
        "disclaimer": "真实云模型在5篇单段公开演示文档、20条固定人工标注问题上的小样本功能回归；有效候选为全部5篇文档，不能据此证明Embedding召回或Rerank增益，也不代表生产准确率、用户满意度或SLA。",
    }
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
