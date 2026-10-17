# =============================================================================
# QA Core 模块说明：backend/benchmarks/run_query_response_cache_load.py
# 模块职责：执行固定公开样本的性能或稳定性回归。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
#!/usr/bin/env python3
"""并发重复问答缓存回归（仅临时公开合成应用）。

该检查刻意让首个运行时调用短暂等待，制造高并发同键突发；断言后续请求要么
合并到该调用，要么命中已完成结果。它不测 Redis、多进程共享缓存、真实模型或
真实业务数据，因此不能当作生产容量/SLA 结论。
"""

from __future__ import annotations

import json
import logging
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier, Lock
from typing import Any

from app import main
from scripts.run_kb_http_acceptance import (
    ACCEPTANCE_LOGIN_NAME,
    ACCEPTANCE_PASSWORD,
    _HttpClient,
    _temporary_kb_server,
)

CONCURRENCY = 48
REQUESTS_PER_WORKER = 3
QUESTION = "你是什么大模型？"


def _percentile(values: list[float], percentile: float) -> float:
    index = max(0, math.ceil(len(values) * percentile) - 1)
    return sorted(values)[index]


def _require_safe_environment() -> None:
    if os.getenv("QA_CORE_TESTING", "").lower() != "true":
        raise RuntimeError("该缓存压力回归只能在 QA_CORE_TESTING=true 下运行。")
    if os.getenv("QA_CORE_EXTERNAL_AI_ENABLED", "").lower() != "false":
        raise RuntimeError("该缓存压力回归要求 QA_CORE_EXTERNAL_AI_ENABLED=false。")


def _login(base_url: str) -> _HttpClient:
    client = _HttpClient(base_url)
    status, body = client.request(
        "POST",
        "/api/v1/auth/login",
        {"login_name": ACCEPTANCE_LOGIN_NAME, "password": ACCEPTANCE_PASSWORD},
    )
    if status != 200:
        raise RuntimeError(f"临时管理员登录失败：{body}")
    return client


def run_cache_load() -> dict[str, Any]:
    _require_safe_environment()
    previous_log_disable_level = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with _temporary_kb_server() as base_url:
            main.query_response_cache.clear()
            clients = [_login(base_url) for _ in range(CONCURRENCY)]
            original_run = main.agent_runtime.run
            runtime_calls = [0]
            runtime_calls_lock = Lock()

            def delayed_run(request):  # noqa: ANN001 - 仅本地压力夹具的最小替身签名
                with runtime_calls_lock:
                    runtime_calls[0] += 1
                time.sleep(0.06)
                return original_run(request)

            main.agent_runtime.run = delayed_run
            try:
                barrier = Barrier(CONCURRENCY)

                def worker(worker_index: int) -> list[tuple[str, float]]:
                    barrier.wait(timeout=10)
                    observations: list[tuple[str, float]] = []
                    for request_index in range(REQUESTS_PER_WORKER):
                        started = time.perf_counter()
                        status, body = clients[worker_index].request(
                            "POST",
                            "/api/v1/chat",
                            {
                                "question": QUESTION,
                                "session_id": f"cache-load-{worker_index}-{request_index}",
                            },
                            csrf=True,
                        )
                        elapsed_ms = (time.perf_counter() - started) * 1_000
                        if status != 200:
                            raise RuntimeError(f"问答 HTTP 状态异常：{status}")
                        cache_status = body.get("cache_status")
                        if cache_status not in {"miss", "hit", "coalesced"}:
                            raise RuntimeError(f"重复独立问答未使用缓存：{cache_status}")
                        observations.append((str(cache_status), elapsed_ms))
                    return observations

                started = time.perf_counter()
                with ThreadPoolExecutor(max_workers=CONCURRENCY) as executor:
                    observations = [
                        item for rows in executor.map(worker, range(CONCURRENCY)) for item in rows
                    ]
                elapsed_seconds = time.perf_counter() - started
            finally:
                main.agent_runtime.run = original_run
            cache_snapshot = main.query_response_cache.snapshot()
    finally:
        logging.disable(previous_log_disable_level)

    statuses = [item[0] for item in observations]
    latencies = [item[1] for item in observations]
    if statuses.count("miss") != 1 or runtime_calls[0] != 1:
        raise RuntimeError("相同并发请求没有收敛为一次真实运行时调用。")
    if statuses.count("hit") + statuses.count("coalesced") != len(statuses) - 1:
        raise RuntimeError("缓存命中/合并统计与成功请求数不一致。")
    return {
        "measured_at": datetime.now(UTC).isoformat(),
        "test_type": "bounded_query_response_cache_concurrency",
        "environment": {
            "temporary_application": True,
            "public_synthetic_data_only": True,
            "external_ai_enabled": False,
            "production_or_pilot_data_used": False,
        },
        "configuration": {
            "concurrency": CONCURRENCY,
            "requests_per_worker": REQUESTS_PER_WORKER,
            "question_kind": "system_info_without_user_text_logging",
        },
        "results": {
            "requests_total": len(observations),
            "runtime_calls": runtime_calls[0],
            "cache_status_counts": {
                status: statuses.count(status) for status in sorted(set(statuses))
            },
            "elapsed_seconds": round(elapsed_seconds, 3),
            "throughput_requests_per_second": round(len(observations) / elapsed_seconds, 2),
            "latency_ms": {
                "p50": round(_percentile(latencies, 0.50), 2),
                "p95": round(_percentile(latencies, 0.95), 2),
                "p99": round(_percentile(latencies, 0.99), 2),
                "max": round(max(latencies), 2),
            },
            "cache_aggregate": cache_snapshot,
        },
        "limitations": [
            "本机单进程短时缓存回归，不代表多进程、Redis 或生产容量。",
            "未调用外部模型，runtime_calls 代表可避免的本地运行时/工具轮次，不是实际费用金额。",
        ],
    }


if __name__ == "__main__":
    print(json.dumps(run_cache_load(), ensure_ascii=False, indent=2))
