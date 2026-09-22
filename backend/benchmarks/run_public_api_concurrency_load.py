# =============================================================================
# QA Core 模块说明：backend/benchmarks/run_public_api_concurrency_load.py
# 模块职责：执行固定公开样本的性能或稳定性回归。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
#!/usr/bin/env python3
"""Run a small concurrent HTTP load check against a temporary synthetic app.

This is a bounded regression check, not a production-capacity benchmark.  It
starts the same disposable application used by the HTTP acceptance test, uses
only its public synthetic fixtures, and exercises routes that must not invoke
an external model provider.
"""

from __future__ import annotations

import json
import logging
import math
import os
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.run_kb_http_acceptance import (  # noqa: E402
    ACCEPTANCE_LOGIN_NAME,
    ACCEPTANCE_PASSWORD,
    _HttpClient,
    _temporary_kb_server,
)

CONCURRENCY = 8
REQUESTS_PER_WORKER = 15
OUTPUT_PATH = Path(__file__).resolve().parent / "results" / "public_api_concurrency_latest.json"


@dataclass(frozen=True)
class RequestMeasurement:
    endpoint: str
    duration_ms: float


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        raise ValueError("Cannot calculate a percentile for an empty sample")
    index = max(0, math.ceil(len(values) * percentile) - 1)
    return sorted(values)[index]


def _request(
    client: _HttpClient, method: str, path: str, body: dict[str, Any] | None = None
) -> tuple[int, dict[str, Any], float]:
    started = time.perf_counter()
    status, response = client.request(method, path, body)
    duration_ms = (time.perf_counter() - started) * 1000
    return status, response, duration_ms


def _login_worker(base_url: str, worker_index: int) -> _HttpClient:
    client = _HttpClient(base_url)
    status, _, _ = _request(
        client,
        "POST",
        "/api/v1/auth/login",
        {"login_name": ACCEPTANCE_LOGIN_NAME, "password": ACCEPTANCE_PASSWORD},
    )
    if status != 200:
        raise RuntimeError(f"worker {worker_index}: login returned HTTP {status}")
    return client


def _exercise_worker(client: _HttpClient, worker_index: int) -> list[RequestMeasurement]:
    measurements: list[RequestMeasurement] = []
    for request_index in range(REQUESTS_PER_WORKER):
        route_index = request_index % 3
        if route_index == 0:
            status, _, duration_ms = _request(client, "GET", "/api/v1/health/live")
            endpoint = "GET /api/v1/health/live"
        elif route_index == 1:
            status, _, duration_ms = _request(client, "GET", "/api/v1/system/status")
            endpoint = "GET /api/v1/system/status"
        else:
            status, response, duration_ms = _request(
                client,
                "POST",
                "/api/v1/chat",
                {
                    "question": "你是什么大模型？",
                    "session_id": f"load-worker-{worker_index}-request-{request_index}",
                },
            )
            endpoint = "POST /api/v1/chat (system_info)"
            if response.get("intent") != "system_info":
                raise RuntimeError(f"worker {worker_index}: unexpected chat intent")

        if status != 200:
            raise RuntimeError(f"worker {worker_index}: {endpoint} returned HTTP {status}")
        measurements.append(RequestMeasurement(endpoint=endpoint, duration_ms=duration_ms))

    return measurements


def run_concurrency_check() -> dict[str, Any]:
    expected_testing = os.getenv("QA_CORE_TESTING", "").lower()
    expected_external_ai = os.getenv("QA_CORE_EXTERNAL_AI_ENABLED", "").lower()
    if expected_testing != "true" or expected_external_ai != "false":
        raise RuntimeError(
            "Refusing to run unless QA_CORE_TESTING=true and "
            "QA_CORE_EXTERNAL_AI_ENABLED=false are explicitly set."
        )

    previous_log_disable_level = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with _temporary_kb_server() as base_url:
            # Login is setup only.  Keeping it outside the measured window makes
            # the request count, elapsed time, and throughput describe the same
            # three-route concurrent workload.
            clients = [_login_worker(base_url, worker_index) for worker_index in range(CONCURRENCY)]
            started = time.perf_counter()
            measurements: list[RequestMeasurement] = []
            with ThreadPoolExecutor(max_workers=CONCURRENCY) as executor:
                futures = [
                    executor.submit(_exercise_worker, client, worker_index)
                    for worker_index, client in enumerate(clients)
                ]
                for future in as_completed(futures):
                    measurements.extend(future.result())
            elapsed_seconds = time.perf_counter() - started
    finally:
        logging.disable(previous_log_disable_level)

    duration_values = [measurement.duration_ms for measurement in measurements]
    endpoint_counts: dict[str, int] = {}
    for measurement in measurements:
        endpoint_counts[measurement.endpoint] = endpoint_counts.get(measurement.endpoint, 0) + 1

    return {
        "measured_at": datetime.now(UTC).isoformat(),
        "test_type": "bounded_concurrent_http_load",
        "environment": {
            "temporary_application": True,
            "public_synthetic_data_only": True,
            "external_ai_enabled": False,
            "production_or_pilot_data_used": False,
        },
        "configuration": {
            "concurrency": CONCURRENCY,
            "requests_per_worker": REQUESTS_PER_WORKER,
            "request_mix": endpoint_counts,
        },
        "results": {
            "requests_total": len(measurements),
            "requests_succeeded": len(measurements),
            "elapsed_seconds": round(elapsed_seconds, 3),
            "throughput_requests_per_second": round(len(measurements) / elapsed_seconds, 2),
            "latency_ms": {
                "mean": round(statistics.fmean(duration_values), 2),
                "p50": round(_percentile(duration_values, 0.50), 2),
                "p95": round(_percentile(duration_values, 0.95), 2),
                "p99": round(_percentile(duration_values, 0.99), 2),
                "max": round(max(duration_values), 2),
            },
        },
        "limitations": [
            "This is a local synthetic regression check, not a production capacity claim.",
            "It does not exercise Redis, Celery, PostgreSQL, document ingestion, retrieval, or external model APIs.",
            "It does not establish browser rendering performance or multi-process deployment capacity.",
        ],
    }


def main() -> None:
    result = run_concurrency_check()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
