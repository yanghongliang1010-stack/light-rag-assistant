# =============================================================================
# QA Core 模块说明：backend/scripts/run_mock_llm_agent_e2e.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""执行一次真实 LLM + 本地公开合成工具的 HTTP 烟测。

此脚本会产生一次 DeepSeek 调用，故不由自动测试或启动脚本调用。它仅接受
固定公开合成问题，且只在 ``test`` Mock 环境下运行。
"""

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
REPOSITORY_ROOT = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_REQUIRED_ENV = {
    "QA_CORE_ENV": "test",
    "QA_CORE_TESTING": "true",
    "QA_CORE_MOCK_SYSTEM_ENABLED": "true",
    "QA_CORE_AGENT_RUNTIME": "pi",
    "QA_CORE_EXTERNAL_AI_ENABLED": "true",
    "QA_CORE_PI_EXTERNAL_MODEL_ENABLED": "true",
    "QA_CORE_PI_MODEL_PROVIDER": "deepseek",
    "QA_CORE_PI_MODEL_ID": "deepseek-v4-flash",
}
_PUBLIC_QUESTION = "公开合成报销单 EXP-10001 的状态和金额是什么？"


def main() -> int:
    _load_local_deepseek_key_if_needed()
    _validate_environment()
    port = _free_loopback_port()
    # 在环境门禁通过后才导入应用，避免 App 进程读取非 Mock 配置。
    from app.main import app

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = Thread(target=server.run, name="qa-core-mock-llm-e2e", daemon=True)
    thread.start()
    try:
        _wait_for_http(port)
        status = _get_json(f"http://127.0.0.1:{port}/api/v1/system/status")
        response = _post_json(
            f"http://127.0.0.1:{port}/api/v1/chat",
            {"session_id": "mock-llm-e2e", "question": _PUBLIC_QUESTION},
        )
        _assert_response(status, response)
    finally:
        server.should_exit = True
        thread.join(timeout=10)

    print(
        json.dumps(
            {
                "success": True,
                "environment": "test/mock_public_synthetic",
                "model": "deepseek/deepseek-v4-flash",
                "agent_runtime": response["agent_runtime"],
                "tool_name": response["tool_name"],
                "answer_mode": response["answer_mode"],
                "mock_data_mode": status["data_mode"],
                "answer_contains_public_fixture_value": "860" in response["answer"],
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
        raise RuntimeError(f"MOCK_LLM_E2E_ENVIRONMENT_INVALID:{','.join(mismatches)}")
    secret = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not secret or any(
        token in secret.lower() for token in ("replace_with", "your_key", "sk-xxx")
    ):
        raise RuntimeError("MOCK_LLM_E2E_CREDENTIAL_MISSING")


def _load_local_deepseek_key_if_needed() -> None:
    """当前进程缺密钥时，只读取本仓库 .env 的对应一项且绝不输出。"""
    if os.getenv("DEEPSEEK_API_KEY", "").strip():
        return
    try:
        lines = (REPOSITORY_ROOT / ".env").read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        candidate = line.strip()
        if not candidate or candidate.startswith("#") or "=" not in candidate:
            continue
        key, value = candidate.split("=", maxsplit=1)
        if key.strip() == "DEEPSEEK_API_KEY":
            os.environ["DEEPSEEK_API_KEY"] = value.strip().strip('"').strip("'")
            return


def _assert_response(status: dict[str, object], response: dict[str, object]) -> None:
    if status.get("data_mode") != "mock_public_synthetic":
        raise RuntimeError("MOCK_LLM_E2E_DATA_BOUNDARY_INVALID")
    if response.get("agent_runtime") != "pi":
        raise RuntimeError("MOCK_LLM_E2E_RUNTIME_INVALID")
    if response.get("answer_mode") != "pi_mock_tool_assisted":
        raise RuntimeError("MOCK_LLM_E2E_ANSWER_MODE_INVALID")
    if response.get("tool_name") != "get_expense_snapshot":
        raise RuntimeError("MOCK_LLM_E2E_TOOL_DECISION_INVALID")
    if not isinstance(response.get("answer"), str) or not response["answer"].strip():
        raise RuntimeError("MOCK_LLM_E2E_MODEL_ANSWER_INVALID")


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
    raise RuntimeError("MOCK_LLM_E2E_SERVER_UNAVAILABLE")


def _get_json(url: str) -> dict[str, object]:
    with urlopen(url, timeout=5) as response:  # noqa: S310 - fixed local loopback endpoint
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError("MOCK_LLM_E2E_RESPONSE_INVALID")
    return payload


def _post_json(url: str, payload: dict[str, str]) -> dict[str, object]:
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=90) as response:  # noqa: S310 - fixed local loopback endpoint
        body = json.loads(response.read().decode("utf-8"))
    if not isinstance(body, dict):
        raise RuntimeError("MOCK_LLM_E2E_RESPONSE_INVALID")
    return body


if __name__ == "__main__":
    raise SystemExit(main())
