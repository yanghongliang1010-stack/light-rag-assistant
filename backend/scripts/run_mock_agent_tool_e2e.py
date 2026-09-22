# =============================================================================
# QA Core 模块说明：backend/scripts/run_mock_agent_tool_e2e.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""无外部模型的 Mock Agent → ToolRegistry → 假数据 HTTP 烟测。"""

from __future__ import annotations

import json
import os
import socket
import sys
import time
from pathlib import Path
from threading import Thread
from urllib.request import Request, urlopen

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_REQUIRED_ENV = {
    "QA_CORE_ENV": "test",
    "QA_CORE_TESTING": "true",
    "QA_CORE_MOCK_SYSTEM_ENABLED": "true",
    "QA_CORE_MULTI_AGENT_ENABLED": "true",
    "QA_CORE_AGENT_RUNTIME": "supervisor",
    "QA_CORE_EXTERNAL_AI_ENABLED": "false",
}
_PUBLIC_QUESTION = "报销单 EXP-10001 的审批进度"
_INVENTORY_LIST_QUESTION = "库存还剩哪些商品？"
_PRODUCT_ANALYSIS_QUESTION = "分析 P1001 怎么卖得更好"
_PRODUCT_ANALYSIS_FOLLOWUP = "下一步怎么优化？"


def main() -> int:
    _validate_environment()
    port = _free_loopback_port()
    # 环境门禁通过后再导入，确保该进程只装配公开合成 Mock。
    from app.main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = Thread(target=server.run, name="qa-core-mock-agent-e2e", daemon=True)
    thread.start()
    try:
        _wait_for_http(port)
        status = _get_json(f"http://127.0.0.1:{port}/api/v1/system/status")
        platform = _get_json(f"http://127.0.0.1:{port}/api/v1/agents/platform")
        response = _post_json(
            f"http://127.0.0.1:{port}/api/v1/chat",
            {"session_id": "mock-agent-e2e", "question": _PUBLIC_QUESTION},
        )
        inventory_list = _post_json(
            f"http://127.0.0.1:{port}/api/v1/chat",
            {"session_id": "mock-inventory-list-e2e", "question": _INVENTORY_LIST_QUESTION},
        )
        product_first = _post_json(
            f"http://127.0.0.1:{port}/api/v1/chat",
            {"session_id": "mock-product-context-e2e", "question": _PRODUCT_ANALYSIS_QUESTION},
        )
        product_followup = _post_json(
            f"http://127.0.0.1:{port}/api/v1/chat",
            {"session_id": "mock-product-context-e2e", "question": _PRODUCT_ANALYSIS_FOLLOWUP},
        )
        runs = _get_json_list(f"http://127.0.0.1:{port}/api/v1/agent-runs")
        _assert_response(
            status, platform, response, inventory_list, product_first, product_followup, runs
        )
    finally:
        server.should_exit = True
        thread.join(timeout=10)

    print(
        json.dumps(
            {
                "success": True,
                "environment": "test/mock_public_synthetic",
                "agent_runtime": response["agent_runtime"],
                "tool_name": response["tool_name"],
                "answer_mode": response["answer_mode"],
                "mock_data_mode": status["data_mode"],
                "run_recording_state": platform["run_recording_state"],
                "recorded_run_count": len(runs),
                "answer_contains_public_fixture_value": "860.00" in response["answer"],
                "inventory_list_tool_called": inventory_list["tool_name"] == "list_inventory",
                "contextual_product_followup_routed": product_followup["intent"]
                == "product_analysis",
            },
            ensure_ascii=False,
        )
    )
    return 0


def _validate_environment() -> None:
    mismatches = [
        name
        for name, expected in _REQUIRED_ENV.items()
        if os.getenv(name, "").strip().lower() != expected
    ]
    if mismatches:
        raise RuntimeError(f"MOCK_AGENT_E2E_ENVIRONMENT_INVALID:{','.join(mismatches)}")


def _assert_response(
    status: dict[str, object],
    platform: dict[str, object],
    response: dict[str, object],
    inventory_list: dict[str, object],
    product_first: dict[str, object],
    product_followup: dict[str, object],
    runs: list[dict[str, object]],
) -> None:
    if status.get("data_mode") != "mock_public_synthetic":
        raise RuntimeError("MOCK_AGENT_E2E_DATA_BOUNDARY_INVALID")
    if response.get("agent_runtime") != "multi_agent_supervisor":
        raise RuntimeError("MOCK_AGENT_E2E_RUNTIME_INVALID")
    if platform.get("active_runtime") != "multi_agent_supervisor":
        raise RuntimeError("MOCK_AGENT_E2E_PLATFORM_RUNTIME_INVALID")
    if platform.get("run_recording_state") != "mock_ephemeral":
        raise RuntimeError("MOCK_AGENT_E2E_RECORDING_STATE_INVALID")
    if not runs or not all("workflow_key" in run and "run_id" in run for run in runs):
        raise RuntimeError("MOCK_AGENT_E2E_RUN_TRACE_INVALID")
    if response.get("answer_mode") != "supervised_tool":
        raise RuntimeError("MOCK_AGENT_E2E_ANSWER_MODE_INVALID")
    if response.get("tool_name") != "get_expense_snapshot":
        raise RuntimeError("MOCK_AGENT_E2E_TOOL_INVALID")
    if "报销金额=860.00" not in str(response.get("answer", "")):
        raise RuntimeError("MOCK_AGENT_E2E_FIXTURE_VALUE_INVALID")
    if inventory_list.get("intent") != "inventory_query":
        raise RuntimeError("MOCK_AGENT_E2E_INVENTORY_ROUTE_INVALID")
    if inventory_list.get("tool_name") != "list_inventory":
        raise RuntimeError("MOCK_AGENT_E2E_INVENTORY_TOOL_INVALID")
    if "P1001 轻羽降噪耳机（库存 28）" not in str(inventory_list.get("answer", "")):
        raise RuntimeError("MOCK_AGENT_E2E_INVENTORY_FIXTURE_VALUE_INVALID")
    if product_first.get("intent") != "product_analysis":
        raise RuntimeError("MOCK_AGENT_E2E_PRODUCT_ANALYSIS_ROUTE_INVALID")
    if set(product_first.get("tool_names") or ()) != {"get_product", "get_product_performance"}:
        raise RuntimeError("MOCK_AGENT_E2E_PRODUCT_DUAL_TOOL_INVALID")
    first_context = product_first.get("session_context")
    if not isinstance(first_context, dict) or first_context.get("entity_id") != "P1001":
        raise RuntimeError("MOCK_AGENT_E2E_CONTEXT_STATE_INVALID")
    if product_followup.get("intent") != "product_analysis" or "P1001" not in str(
        product_followup.get("resolved_question", "")
    ):
        raise RuntimeError("MOCK_AGENT_E2E_CONTEXT_FOLLOWUP_INVALID")


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
        candidate.bind(("127.0.0.1", 0))
        return int(candidate.getsockname()[1])


def _wait_for_http(port: int) -> None:
    endpoint = f"http://127.0.0.1:{port}/api/v1/health/live"
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            _get_json(endpoint)
            return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("MOCK_AGENT_E2E_SERVER_UNAVAILABLE")


def _get_json(url: str) -> dict[str, object]:
    with urlopen(url, timeout=5) as response:  # noqa: S310 - fixed local loopback endpoint
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError("MOCK_AGENT_E2E_RESPONSE_INVALID")
    return payload


def _get_json_list(url: str) -> list[dict[str, object]]:
    with urlopen(url, timeout=5) as response:  # noqa: S310 - fixed local loopback endpoint
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, list) or not all(isinstance(item, dict) for item in payload):
        raise RuntimeError("MOCK_AGENT_E2E_RESPONSE_INVALID")
    return payload


def _post_json(url: str, payload: dict[str, str]) -> dict[str, object]:
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=15) as response:  # noqa: S310 - fixed local loopback endpoint
        body = json.loads(response.read().decode("utf-8"))
    if not isinstance(body, dict):
        raise RuntimeError("MOCK_AGENT_E2E_RESPONSE_INVALID")
    return body


if __name__ == "__main__":
    raise SystemExit(main())
