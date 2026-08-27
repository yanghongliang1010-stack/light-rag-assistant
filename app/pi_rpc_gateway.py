"""QA Core 到项目专用 Pi RPC sidecar 的最小受控网关。"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from uuid import uuid4

from app.agent_runtime import AgentRuntimeRequest
from app.pi_tool_bridge import PiToolBridgeServer
from app.tool_registry import ToolRegistry

_MAX_RPC_OUTPUT_BYTES = 16 * 1024
_DEFAULT_TIMEOUT_SECONDS = 10.0


class PiRpcGatewayError(RuntimeError):
    """Pi sidecar 不可用时的稳定内部错误。"""


@dataclass(frozen=True)
class PiRuntimeState:
    model_configured: bool
    model_provider: str | None
    model_id: str | None
    no_builtin_tools: bool
    no_session: bool
    offline: bool
    extension_loaded: bool


class PiRpcGateway:
    """运行最小 Pi sidecar 探测，不向 Pi 发送业务问题或业务数据。"""

    runtime_ref = "pi-rpc-sidecar-v1"

    def __init__(
        self,
        *,
        runtime_root: Path | None = None,
        timeout_seconds: float = _DEFAULT_TIMEOUT_SECONDS,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        tool_registry: ToolRegistry | None = None,
    ) -> None:
        self._runtime_root = runtime_root or Path(__file__).resolve().parent.parent / "pi-runtime"
        self._timeout_seconds = timeout_seconds
        self._runner = runner
        self._tool_registry = tool_registry
        self._tool_bridge: PiToolBridgeServer | None = None

    def get_state(self) -> PiRuntimeState:
        """执行 Pi 的离线 `get_state`；不发送问题、模型输入或工具调用。"""
        sidecar = self._runtime_root / "scripts" / "rpc-gateway.mjs"
        if not sidecar.is_file():
            raise PiRpcGatewayError("PI_RPC_SIDECAR_MISSING")
        request_id = f"qa-core-pi-state-{uuid4()}"
        request = json.dumps({"id": request_id, "type": "get_state"}) + "\n"
        try:
            completed = self._runner(
                ["node", str(sidecar)],
                input=request,
                text=True,
                capture_output=True,
                cwd=self._runtime_root,
                env=_sidecar_environment(tool_bridge_socket=self._tool_bridge_socket()),
                timeout=self._timeout_seconds,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise PiRpcGatewayError("PI_RPC_SIDECAR_UNAVAILABLE") from error
        if completed.returncode != 0:
            raise PiRpcGatewayError("PI_RPC_SIDECAR_UNAVAILABLE")
        return _parse_state_response(completed.stdout, request_id)

    def model_preflight(self) -> PiRuntimeState:
        """核验已配置模型的公开标识；不发送 Prompt 或调用模型。"""
        state = self.get_state()
        if not (
            state.model_configured
            and state.model_provider
            and state.model_id
            and state.no_builtin_tools
            and state.no_session
            and state.offline
            and state.extension_loaded
        ):
            raise PiRpcGatewayError("PI_MODEL_PREFLIGHT_NOT_READY")
        return state

    def close(self) -> None:
        """释放为 Pi 创建的单次进程内 Unix Socket 工具桥接。"""
        if self._tool_bridge is not None:
            self._tool_bridge.close()
            self._tool_bridge = None

    def _tool_bridge_socket(self) -> str | None:
        if self._tool_registry is None:
            return None
        if self._tool_bridge is None:
            self._tool_bridge = PiToolBridgeServer(self._tool_registry)
        return str(self._tool_bridge.start())

    def run(self, request: AgentRuntimeRequest):
        """验证 Pi 进程边界后拒绝尚未配置的 Pi 聊天运行时。

        Phase 5 只接入 RPC transport。实际问答需要下一阶段的白名单工具与
        Extension；在此之前不能把问题交给没有业务证据能力的 Pi。
        """
        del request
        self.get_state()
        raise PiRpcGatewayError("PI_RUNTIME_CHAT_NOT_CONFIGURED")

    def probe_tool_bridge(self) -> dict[str, object]:
        """执行固定公开合成工具探针，不发送业务问题或调用模型。"""
        if self._tool_registry is None:
            raise PiRpcGatewayError("PI_TOOL_BRIDGE_NOT_CONFIGURED")
        sidecar = self._runtime_root / "scripts" / "rpc-tool-probe-gateway.mjs"
        if not sidecar.is_file():
            raise PiRpcGatewayError("PI_TOOL_PROBE_SIDECAR_MISSING")
        request_id = f"qa-core-pi-tool-probe-{uuid4()}"
        request = json.dumps({"id": request_id, "type": "tool_probe"}) + "\n"
        completed = self._run_sidecar(
            sidecar,
            request,
            tool_bridge_socket=self._tool_bridge_socket(),
        )
        return _parse_tool_probe_response(completed.stdout, request_id)

    def _run_sidecar(
        self,
        sidecar: Path,
        request: str,
        *,
        tool_bridge_socket: str | None,
    ) -> subprocess.CompletedProcess[str]:
        try:
            completed = self._runner(
                ["node", str(sidecar)],
                input=request,
                text=True,
                capture_output=True,
                cwd=self._runtime_root,
                env=_sidecar_environment(tool_bridge_socket=tool_bridge_socket),
                timeout=self._timeout_seconds,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise PiRpcGatewayError("PI_RPC_SIDECAR_UNAVAILABLE") from error
        if completed.returncode != 0:
            raise PiRpcGatewayError("PI_RPC_SIDECAR_UNAVAILABLE")
        return completed


def pi_gateway_from_environment(
    *, tool_registry: ToolRegistry | None = None
) -> PiRpcGateway | None:
    """仅在明确选择 Pi 运行时时创建 sidecar Gateway。"""
    mode = os.getenv("QA_CORE_AGENT_RUNTIME", "qa_core").strip().lower() or "qa_core"
    if mode != "pi":
        return None
    return PiRpcGateway(tool_registry=tool_registry)


def _sidecar_environment(*, tool_bridge_socket: str | None = None) -> dict[str, str]:
    """只传递 Pi 启动需要的基础环境；sidecar 自行创建临时 Pi 配置目录。"""
    environment = {
        "HOME": os.getenv("HOME", ""),
        "LANG": os.getenv("LANG", "C.UTF-8"),
        "LC_CTYPE": os.getenv("LC_CTYPE", "C.UTF-8"),
        "PATH": os.getenv("PATH", ""),
        "TMPDIR": os.getenv("TMPDIR", "/tmp"),
        "PI_OFFLINE": "1",
        "PI_SKIP_VERSION_CHECK": "1",
        "PI_TELEMETRY": "0",
    }
    if tool_bridge_socket is not None:
        environment["QA_CORE_PI_TOOL_BRIDGE_SOCKET"] = tool_bridge_socket
    return environment


def _parse_state_response(stdout: str, expected_id: str) -> PiRuntimeState:
    if len(stdout.encode("utf-8")) > _MAX_RPC_OUTPUT_BYTES:
        raise PiRpcGatewayError("PI_RPC_RESPONSE_TOO_LARGE")
    try:
        messages = [json.loads(line) for line in stdout.splitlines() if line.strip()]
    except json.JSONDecodeError as error:
        raise PiRpcGatewayError("PI_RPC_RESPONSE_INVALID") from error
    if len(messages) != 1:
        raise PiRpcGatewayError("PI_RPC_RESPONSE_INVALID")
    message = messages[0]
    if not isinstance(message, dict):
        raise PiRpcGatewayError("PI_RPC_RESPONSE_INVALID")
    data = message.get("data")
    if (
        message.get("id") != expected_id
        or message.get("type") != "response"
        or message.get("command") != "get_state"
        or message.get("success") is not True
        or not isinstance(data, dict)
    ):
        raise PiRpcGatewayError("PI_RPC_RESPONSE_INVALID")
    values = ("modelConfigured", "noBuiltinTools", "noSession", "offline", "extensionLoaded")
    if any(not isinstance(data.get(key), bool) for key in values):
        raise PiRpcGatewayError("PI_RPC_RESPONSE_INVALID")
    provider = data.get("modelProvider")
    model_id = data.get("modelId")
    if provider is not None and not isinstance(provider, str):
        raise PiRpcGatewayError("PI_RPC_RESPONSE_INVALID")
    if model_id is not None and not isinstance(model_id, str):
        raise PiRpcGatewayError("PI_RPC_RESPONSE_INVALID")
    if data["modelConfigured"] != bool(provider and model_id):
        raise PiRpcGatewayError("PI_RPC_RESPONSE_INVALID")
    return PiRuntimeState(
        model_configured=data["modelConfigured"],
        model_provider=provider,
        model_id=model_id,
        no_builtin_tools=data["noBuiltinTools"],
        no_session=data["noSession"],
        offline=data["offline"],
        extension_loaded=data["extensionLoaded"],
    )


def _parse_tool_probe_response(stdout: str, expected_id: str) -> dict[str, object]:
    if len(stdout.encode("utf-8")) > _MAX_RPC_OUTPUT_BYTES:
        raise PiRpcGatewayError("PI_RPC_RESPONSE_TOO_LARGE")
    try:
        messages = [json.loads(line) for line in stdout.splitlines() if line.strip()]
    except json.JSONDecodeError as error:
        raise PiRpcGatewayError("PI_RPC_RESPONSE_INVALID") from error
    if len(messages) != 1 or not isinstance(messages[0], dict):
        raise PiRpcGatewayError("PI_RPC_RESPONSE_INVALID")
    message = messages[0]
    data = message.get("data")
    result = data.get("result") if isinstance(data, dict) else None
    if (
        message.get("id") != expected_id
        or message.get("type") != "response"
        or message.get("command") != "tool_probe"
        or message.get("success") is not True
        or not isinstance(result, dict)
        or result.get("success") is not True
        or result.get("tool_name") != "get_product"
        or not isinstance(result.get("data"), dict)
    ):
        raise PiRpcGatewayError("PI_RPC_RESPONSE_INVALID")
    return result
