# =============================================================================
# QA Core 模块说明：backend/benchmarks/run_connector_mock_load.py
# 模块职责：执行固定公开样本的性能或稳定性回归。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
#!/usr/bin/env python3
"""公开合成 Connector 的有界并发容量回归。"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CONCURRENCY = 8
CALLS_PER_WORKER = 15


def main() -> int:
    _validate_environment()
    from app.mock_system import build_mock_system_services
    from app.tool_registry import ToolAccessContext, create_read_only_tool_registry

    services = build_mock_system_services()
    registry = create_read_only_tool_registry(
        commerce=services.commerce,
        structured_metrics=services.retail_metrics,
        authorized_rag=services.authorized_rag,
        finance_metrics=services.domain_services.finance_metrics,
        crm_metrics=services.domain_services.crm_metrics,
        snapshot_services=services.domain_services.snapshot_services,
        product_performance=services.product_performance,
    )
    owner = ToolAccessContext(actor_role="owner", read_only=True)
    prior_log_threshold = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=CONCURRENCY) as executor:
            futures = [executor.submit(_run_worker, registry, owner) for _ in range(CONCURRENCY)]
            timings = [timing for future in as_completed(futures) for timing in future.result()]
        elapsed = time.perf_counter() - started
    finally:
        logging.disable(prior_log_threshold)
    expected = CONCURRENCY * CALLS_PER_WORKER
    health = registry.connector_health()
    if len(timings) != expected or any(item["state"] != "closed" for item in health):
        raise RuntimeError("CONNECTOR_MOCK_LOAD_INCOMPLETE")
    p95 = sorted(timings)[int((len(timings) - 1) * 0.95)]
    print(
        json.dumps(
            {
                "success": True,
                "test_type": "bounded_public_synthetic_connector_load",
                "environment": "test/mock_public_synthetic",
                "concurrency": CONCURRENCY,
                "calls_completed": expected,
                "elapsed_seconds": round(elapsed, 3),
                "throughput_calls_per_second": round(expected / elapsed, 2),
                "p95_latency_ms": round(p95, 2),
                "connector_health": health,
                "limitations": [
                    "Uses repository public-synthetic fixtures only.",
                    "Does not contact a real business system or external model.",
                    "Does not establish production capacity, network latency, or SLA.",
                ],
            },
            ensure_ascii=False,
        )
    )
    return 0


def _validate_environment() -> None:
    expected = {
        "QA_CORE_ENV": "test",
        "QA_CORE_TESTING": "true",
        "QA_CORE_EXTERNAL_AI_ENABLED": "false",
        "QA_CORE_CATALOG_SOURCE": "bundled",
    }
    invalid = [key for key, value in expected.items() if os.getenv(key, "").lower() != value]
    if invalid:
        raise RuntimeError(f"CONNECTOR_MOCK_LOAD_ENVIRONMENT_INVALID:{','.join(invalid)}")


def _run_worker(registry, owner) -> list[float]:
    timings: list[float] = []
    for _ in range(CALLS_PER_WORKER):
        started = time.perf_counter()
        result = registry.execute("get_product", {"product_id": "P1001"}, context=owner)
        timings.append((time.perf_counter() - started) * 1000)
        if not result.success:
            raise RuntimeError(f"CONNECTOR_MOCK_LOAD_TOOL_FAILURE:{result.error_code}")
    return timings


if __name__ == "__main__":
    raise SystemExit(main())
