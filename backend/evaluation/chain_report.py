"""运行公开合成逐层评测并输出机器可读证据及 Markdown 报告。"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import logging
import math
import platform
import statistics
import time
import unittest
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from evaluation.heldout_cases import HELDOUT_CASES
from evaluation.intent_cases import evaluate_routing
from evaluation.retrieval_cases import INDEPENDENT_CORPUS
from tests.test_authorized_rag_quality import evaluate_authorized_quality
from tests.test_chain_quality import MEASUREMENTS, DatabaseChainQualityTests
from tests.test_chunking_quality import evaluate_quality as evaluate_chunking
from tests.test_prompt_quality import evaluate_corpus, evaluate_final_output_guard
from tests.test_retrieval_quality import evaluate_dataset
from tests.test_retrieval_quality import evaluate_quality as evaluate_retrieval

ROOT = Path(__file__).resolve().parents[2]


def latency_summary(values):
    ordered = sorted(values)
    if not ordered:
        return {"samples": 0}
    return {
        "samples": len(values),
        "mean_ms": round(statistics.mean(values), 4),
        **{
            f"p{percentile}_ms": round(
                ordered[max(0, math.ceil(len(ordered) * percentile / 100) - 1)], 4
            )
            for percentile in (50, 95, 99)
        },
    }


def execute_report(output: Path):
    output.mkdir(parents=True, exist_ok=True)
    logging.getLogger("qa_core").setLevel(logging.CRITICAL)
    logging.getLogger("httpx").setLevel(logging.CRITICAL)
    started = time.perf_counter()
    stages = {}
    for name, evaluate in (
        ("intent", evaluate_routing),
        ("chunking", evaluate_chunking),
        ("retrieval", evaluate_retrieval),
        ("authorized_rag", evaluate_authorized_quality),
        ("prompt_provider", evaluate_corpus),
        ("output_guard", evaluate_final_output_guard),
        ("fresh_heldout", lambda: evaluate_dataset(INDEPENDENT_CORPUS, HELDOUT_CASES)),
        (
            "fresh_heldout_authorized",
            lambda: evaluate_authorized_quality(INDEPENDENT_CORPUS, HELDOUT_CASES),
        ),
    ):
        stage_started = time.perf_counter()
        stages[name] = evaluate()
        stages[name]["evaluation_elapsed_ms"] = (time.perf_counter() - stage_started) * 1000
        print(f"已完成 {name}", flush=True)
    MEASUREMENTS["database"].clear()
    MEASUREMENTS["fastapi"].clear()
    test_stream = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DatabaseChainQualityTests)
    result = unittest.TextTestRunner(stream=test_stream, verbosity=1).run(suite)
    (output / "database-test-log.txt").write_text(test_stream.getvalue(), encoding="utf-8")
    stages["database_fastapi"] = {
        "independent_questions": len(DatabaseChainQualityTests.cases),
        "generated_fact_rows": DatabaseChainQualityTests.fixture.fact_row_count,
        "database": {
            "passed": len(MEASUREMENTS["database"]),
            "latency": latency_summary([case["latency_ms"] for case in MEASUREMENTS["database"]]),
            "domains": dict(Counter(case["domain"] for case in MEASUREMENTS["database"])),
        },
        "fastapi": {
            "passed": len(MEASUREMENTS["fastapi"]),
            "latency": latency_summary([case["latency_ms"] for case in MEASUREMENTS["fastapi"]]),
            "domains": dict(Counter(case["domain"] for case in MEASUREMENTS["fastapi"])),
        },
        "test_methods": result.testsRun,
        "failures": [test.id() for test, _ in result.failures],
        "errors": [test.id() for test, _ in result.errors],
        "latency_scope": "warm isolated SQLite actual SQL / authenticated in-process ASGI; cache disabled; includes request and auth; excludes seed and login; no network or cloud latency",
        "gold_scope": "637 date/metric/range combinations from fixed-seed independently generated Decimal ledger; same questions tested at two layers, not 1274 independent user questions",
    }
    gold = [
        {
            "case_id": case.case_id,
            "question": case.question,
            "domain": case.domain,
            "metric": case.metric.value,
            "expected_source": f"public-chain-{case.domain}",
            "expected_version": DatabaseChainQualityTests.fixture.versions[case.domain],
            "expected": [
                {"date": day.isoformat(), "value": str(value) if value is not None else None}
                for day, value in case.expected
            ],
        }
        for case in DatabaseChainQualityTests.cases.values()
    ]
    (output / "database-gold.json").write_text(
        json.dumps({"seed": 20261004, "questions": gold}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    source_files = sorted((ROOT / "backend/app").glob("*.py")) + sorted(
        (ROOT / "backend/evaluation").glob("*.py")
    )
    source_files += sorted((ROOT / "backend/tests").glob("test_*.py")) + [
        ROOT / "backend/scripts/run_qa_chain_evaluation.py",
        ROOT / "backend/scripts/run_public_tests.py",
        ROOT / "backend/scripts/run_stability_release_checks.sh",
        ROOT / "backend/benchmarks/run_query_response_cache_load.py",
        ROOT / "frontend/src/api/client.js",
        ROOT / "frontend/tests/api-recovery.test.mjs",
        ROOT / "frontend/e2e/workspace.spec.mjs",
    ]
    payload = {
        "measured_at": datetime.now(UTC).isoformat(),
        "report_version": "qa-chain-v1",
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "public_synthetic_only": True,
            "pilot_data_used": False,
            "external_model_calls": 0,
            "cache_enabled": False,
        },
        "source_sha256": {
            str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in source_files
        },
        "stages": stages,
        "external_models": {
            "status": "NOT_RUN_PENDING_AUTHORIZATION",
            "model_answer_accuracy": None,
            "semantic_hallucination_rate": None,
            "dense_embedding_quality": None,
            "cloud_rerank_quality": None,
            "intent_classifier_accuracy": None,
            "intent_classifier_status": "NOT_CONNECTED; strict JSON refinement tested offline only",
            "reason": "真实提供方、公开合成字段和费用须明确批准；未将Mock合同通过率替代真实模型准确率。",
        },
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "limitations": [
            "固定合成语料与规则场景，不代表真实用户分布、生产准确率或SLA。",
            "本地TF-IDF是稀疏向量，BM25是词项检索，覆盖重排是本地规则；云Embedding/Rerank只验证数学和Mock协议。",
            "原120题保留标签缺陷；独立52题单列，不借修标签提高旧集分数。",
            "52题与后续40题已用于修复；40题首次未见结果保留在heldout-first-pass.json，最终复测属于回归，不代表未见泛化。",
            "Prompt和Guard是输入/输出合同检查，不等于真实模型遵循率或开放语义幻觉判定。",
            "切分覆盖对规范化正文逐字符核验，不包含被规范化去除的首尾空白；原父块边界和应用桥接分别记录。",
        ],
    }
    (output / "results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    with (output / "database-latency.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file, fieldnames=["stage", "case_id", "domain", "passed", "latency_ms"]
        )
        writer.writeheader()
        for stage, cases in MEASUREMENTS.items():
            writer.writerows({"stage": stage, **case} for case in cases)
    summary = render_summary(payload)
    (output / "SUMMARY.md").write_text(summary, encoding="utf-8")
    print(
        json.dumps(
            {
                "report": str(output / "SUMMARY.md"),
                "sql": len(MEASUREMENTS["database"]),
                "api": len(MEASUREMENTS["fastapi"]),
                "test_methods": result.testsRun,
                "test_failures": len(result.failures) + len(result.errors),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    return 0 if result.wasSuccessful() else 1


def render_summary(payload):
    stages = payload["stages"]
    lines = [
        "# 问答链路自动评测结果",
        "",
        f"采样时间：{payload['measured_at']}。仅使用公开合成数据。",
        "",
        "| 层级 | 本轮结果 |",
        "| --- | --- |",
        f"| 意图识别 | {stages['intent']['correct']}/{stages['intent']['case_count']} |",
        f"| 切分文档场景 | {stages['chunking']['document_scenarios']}，逐性质计数见 results.json |",
        f"| Prompt/Provider 合同 | {stages['prompt_provider']['passed']}/{stages['prompt_provider']['total']} |",
        f"| 授权RAG至少一条命中/拒答 | {stages['authorized_rag']['passed']}/{stages['authorized_rag']['sample_count']}；无事实拒答 {stages['authorized_rag']['correct_abstention_count']}/6 |",
        f"| 授权RAG可答题完整依据 | {stages['authorized_rag']['complete_evidence_count'] - stages['authorized_rag']['correct_abstention_count']}/{stages['authorized_rag']['sample_count'] - stages['authorized_rag']['unanswerable_count']} |",
        f"| 最终输出守卫 | {stages['output_guard']['passed']}/{stages['output_guard']['total']} |",
        f"| 实际SQL金标准 | {stages['database_fastapi']['database']['passed']}/637 |",
        f"| 实际登录FastAPI金标准 | {stages['database_fastapi']['fastapi']['passed']}/637 |",
        f"| 后续40题授权RAG复测 | {stages['fresh_heldout_authorized']['passed']}/40；无事实拒答 {stages['fresh_heldout_authorized']['correct_abstention_count']}/3；首次结果另存 |",
        "| 真实模型准确率/幻觉率 | 未测，等待提供方与费用批准 |",
        "",
        "两个 SQL/API 层运行相同的637个问题，分别计层级检查，不合并为1274个独立问题。",
        "",
        "## 检索与排序",
        "",
        "| 语料 | 路径 | Top1 | Recall@3 | MRR@3 | nDCG@3 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    datasets = [
        (corpus, stages["retrieval"][corpus])
        for corpus in ("existing_58_docs_120_questions", "independent_acceptance")
    ] + [("fresh_heldout", stages["fresh_heldout"])]
    for corpus, dataset in datasets:
        for method, values in dataset["methods"].items():
            metrics = values["k_curves"]["3"]
            lines.append(
                f"| {corpus} | {method} | {values['top1_hit_count']}/{dataset['answerable_question_count']} | {metrics['recall']:.4f} | {metrics['mrr']:.4f} | {metrics['ndcg']:.4f} |"
            )
    lines.extend(
        [
            "",
            "## 响应耗时",
            "",
            "| 路径 | N | P50 ms | P95 ms | P99 ms |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for stage in ("database", "fastapi"):
        metrics = stages["database_fastapi"][stage]["latency"]
        lines.append(
            f"| {stage} | {metrics['samples']} | {metrics['p50_ms']} | {metrics['p95_ms']} | {metrics['p99_ms']} |"
        )
    lines.extend(
        [
            "",
            "耗时为本机隔离 SQLite／ASGI、关闭响应缓存后的热请求；不包含 TCP、云模型、播种与登录，不能当作生产SLA。",
            "",
            "## 未通过与边界",
            "",
        ]
    )
    for case in stages["authorized_rag"]["failures"]:
        lines.append(
            f"- `{case['case_id']}`：{case['question']}；期望 {case['expected_sources']}；返回 {case['returned_sources']}。"
        )
    for case in stages["fresh_heldout_authorized"]["failures"]:
        lines.append(
            f"- 新表达 `{case['case_id']}`：{case['question']}；期望 {case['expected_sources']}；返回 {case['returned_sources']}。"
        )
    for case in stages["authorized_rag"]["cases"]:
        if case["passed"] and not case["all_evidence"]:
            lines.append(
                f"- 不完整 `{case['case_id']}`：{case['question']}；期望全部 {case['expected_sources']}；返回 {case['returned_sources']}。"
            )
    for limitation in payload["limitations"]:
        lines.append(f"- {limitation}")
    lines.extend(
        [
            "",
            "全部分项、逐题结果、源码指纹见 [results.json](results.json)，637题独立期望值见 [database-gold.json](database-gold.json)，SQL/API耗时逐题明细见 [database-latency.csv](database-latency.csv)。",
            "",
        ]
    )
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    return execute_report(args.output.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
