# =============================================================================
# QA Core 模块说明：backend/benchmarks/run_mock_agent_scenario_load.py
# 模块职责：执行固定公开样本的性能或稳定性回归。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
#!/usr/bin/env python3
"""受控多 Agent 场景负载回归：仅临时 Mock、只读工具和进程内轨迹。

这不是 PostgreSQL/Redis/真实模型压测。它验证并发下的路由、上下文承接、
Supervisor 委派、工具白名单与轨迹 API 能持续返回受控结果。
"""

from __future__ import annotations

import json
import os
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from threading import Thread
from urllib.request import Request, urlopen

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CONCURRENCY = 6
SCENARIOS_PER_WORKER = 8


def main() -> int:
    _validate_environment()
    port = _free_loopback_port()
    from app.main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = Thread(target=server.run, name="qa-core-mock-scenario-load", daemon=True)
    thread.start()
    try:
        _wait_for_http(port)
        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=CONCURRENCY) as executor:
            futures = [executor.submit(_run_worker, port, worker) for worker in range(CONCURRENCY)]
            results = [future.result() for future in as_completed(futures)]
        elapsed = time.perf_counter() - started
        runs = _get_json_list(f"http://127.0.0.1:{port}/api/v1/agent-runs?limit=50")
    finally:
        server.should_exit = True
        thread.join(timeout=10)

    completed = sum(results)
    expected = CONCURRENCY * SCENARIOS_PER_WORKER
    if completed != expected or not runs:
        raise RuntimeError("MOCK_AGENT_SCENARIO_LOAD_INCOMPLETE")
    print(
        json.dumps(
            {
                "success": True,
                "test_type": "bounded_mock_multi_agent_scenario_load",
                "environment": "test/mock_public_synthetic",
                "concurrency": CONCURRENCY,
                "scenarios_completed": completed,
                "recorded_runs_sample": len(runs),
                "elapsed_seconds": round(elapsed, 3),
                "throughput_scenarios_per_second": round(completed / elapsed, 2),
                "limitations": [
                    "No external model call was made.",
                    "Uses in-memory Mock data and ephemeral run records only.",
                    "Does not measure PostgreSQL, Redis, Celery, RAG ingestion, browser rendering, or production capacity.",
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
        "QA_CORE_MOCK_SYSTEM_ENABLED": "true",
        "QA_CORE_MULTI_AGENT_ENABLED": "true",
        "QA_CORE_AGENT_RUNTIME": "supervisor",
        "QA_CORE_EXTERNAL_AI_ENABLED": "false",
    }
    invalid = [key for key, value in expected.items() if os.getenv(key, "").lower() != value]
    if invalid:
        raise RuntimeError(f"MOCK_AGENT_SCENARIO_LOAD_ENVIRONMENT_INVALID:{','.join(invalid)}")


def _run_worker(port: int, worker: int) -> int:
    base = f"http://127.0.0.1:{port}/api/v1/chat"
    completed = 0
    for index in range(SCENARIOS_PER_WORKER):
        session_id = f"scenario-load-{worker}-{index}"
        first = _post_json(base, {"session_id": session_id, "question": "查询 P1001 商品信息"})
        followup = _post_json(
            base, {"session_id": session_id, "question": "继续分析一下怎么卖得更好"}
        )
        expense = _post_json(
            base,
            {"session_id": f"expense-{worker}-{index}", "question": "报销单 EXP-10001 的审批进度"},
        )
        if (
            first.get("intent") != "product_query"
            or followup.get("intent") != "product_analysis"
            or "get_product_performance" not in (followup.get("tool_names") or [])
            or expense.get("tool_name") != "get_expense_snapshot"
        ):
            raise RuntimeError("MOCK_AGENT_SCENARIO_LOAD_RESPONSE_INVALID")
        completed += 1
    return completed


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
        candidate.bind(("127.0.0.1", 0))
        return int(candidate.getsockname()[1])


def _wait_for_http(port: int) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            _get_json(f"http://127.0.0.1:{port}/api/v1/health/live")
            return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("MOCK_AGENT_SCENARIO_LOAD_SERVER_UNAVAILABLE")


def _post_json(url: str, payload: dict[str, str]) -> dict[str, object]:
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=10) as response:  # noqa: S310 - fixed local loopback endpoint
        body = json.loads(response.read().decode("utf-8"))
    if not isinstance(body, dict):
        raise RuntimeError("MOCK_AGENT_SCENARIO_LOAD_RESPONSE_INVALID")
    return body


def _get_json(url: str) -> dict[str, object]:
    with urlopen(url, timeout=5) as response:  # noqa: S310 - fixed local loopback endpoint
        body = json.loads(response.read().decode("utf-8"))
    if not isinstance(body, dict):
        raise RuntimeError("MOCK_AGENT_SCENARIO_LOAD_RESPONSE_INVALID")
    return body


def _get_json_list(url: str) -> list[dict[str, object]]:
    with urlopen(url, timeout=5) as response:  # noqa: S310 - fixed local loopback endpoint
        body = json.loads(response.read().decode("utf-8"))
    if not isinstance(body, list) or not all(isinstance(item, dict) for item in body):
        raise RuntimeError("MOCK_AGENT_SCENARIO_LOAD_RESPONSE_INVALID")
    return body


if __name__ == "__main__":
    raise SystemExit(main())
