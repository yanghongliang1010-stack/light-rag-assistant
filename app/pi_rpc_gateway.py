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
from app.pi_turn_trace import PiTurnSummary, PiTurnTrace, PiTurnTraceError
from app.tool_registry import ToolRegistry

_MAX_RPC_OUTPUT_BYTES = 16 * 1024
_DEFAULT_TIMEOUT_SECONDS = 10.0
_MODEL_PROBE_TIMEOUT_SECONDS = 30.0
_BUSINESS_TURN_TIMEOUT_SECONDS = 75.0
_DEEPSEEK_PROVIDER = "deepseek"
_DEEPSEEK_MODEL_ID = "deepseek-v4-flash"
_ALLOWED_OUTBOUND_DOMAINS = frozenset({"public_synthetic", "uci"})
_MAX_BUSINESS_QUESTION_CHARS = 1000
_MODEL_PROBE_ALLOWED_TOOLS = frozenset(
    {
        "query_metric",
        "search_authorized_knowledge",
        "get_product",
        "get_order_snapshot",
        # 阶段 14：域指标与受控单据快照工具
        "query_finance_metric",
        "query_crm_metric",
        "get_expense_snapshot",
        "get_lead_snapshot",
        "get_refund_snapshot",
    }
)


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


@dataclass(frozen=True)
class PiExternalModelConfig:
    """允许传给单次 Pi sidecar 的最小非秘密模型标识。"""

    provider: str
    model_id: str


@dataclass(frozen=True)
class PiSyntheticModelProbe:
    """公开合成单轮模型探针的安全摘要，不保存提示词或模型正文。"""

    provider: str
    model_id: str
    response_confirmed: bool
    turn_summary: PiTurnSummary


@dataclass(frozen=True)
class PiBusinessTurnSummary:
    """受控业务单轮回合的安全摘要；回答正文只返回给调用方，不落盘。"""

    provider: str
    model_id: str
    outbound_domain: str
    reply_text: str
    turn_summary: PiTurnSummary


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
        model_config: PiExternalModelConfig | None = None,
    ) -> None:
        self._runtime_root = runtime_root or Path(__file__).resolve().parent.parent / "pi-runtime"
        self._timeout_seconds = timeout_seconds
        self._runner = runner
        self._tool_registry = tool_registry
        self._model_config = model_config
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
                env=_sidecar_environment(
                    tool_bridge_socket=self._tool_bridge_socket(), model_config=self._model_config
                ),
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

    def probe_public_synthetic_model(self) -> PiSyntheticModelProbe:
        """只发送固定公开探针，不接收业务问题、工具结果或知识库内容。"""
        if self._model_config is None:
            raise PiRpcGatewayError("PI_MODEL_PREFLIGHT_NOT_READY")
        sidecar = self._runtime_root / "scripts" / "rpc-model-probe-gateway.mjs"
        if not sidecar.is_file():
            raise PiRpcGatewayError("PI_MODEL_PROBE_SIDECAR_MISSING")
        request_id = f"qa-core-pi-model-probe-{uuid4()}"
        request = json.dumps({"id": request_id, "type": "public_synthetic_model_probe"}) + "\n"
        completed = self._run_sidecar(
            sidecar,
            request,
            tool_bridge_socket=None,
            model_config=self._model_config,
            timeout_seconds=_MODEL_PROBE_TIMEOUT_SECONDS,
        )
        return _parse_synthetic_model_probe_response(
            completed.stdout,
            expected_id=request_id,
            expected_model=self._model_config,
        )

    def run_business_turn(
        self,
        *,
        question: str,
        outbound_domain: str,
    ) -> PiBusinessTurnSummary:
        """执行一次受控业务单轮回合（只读工具 + 已批准外发域）。"""
        if self._model_config is None:
            raise PiRpcGatewayError("PI_MODEL_PREFLIGHT_NOT_READY")
        if self._tool_registry is None:
            raise PiRpcGatewayError("PI_TOOL_BRIDGE_NOT_CONFIGURED")
        if outbound_domain not in _ALLOWED_OUTBOUND_DOMAINS:
            raise PiRpcGatewayError("PI_TURN_OUTBOUND_DOMAIN_NOT_ALLOWED")
        normalized_question = question.strip()
        if not normalized_question or len(normalized_question) > _MAX_BUSINESS_QUESTION_CHARS:
            raise PiRpcGatewayError("PI_TURN_QUESTION_REJECTED")
        sidecar = self._runtime_root / "scripts" / "rpc-business-turn-gateway.mjs"
        if not sidecar.is_file():
            raise PiRpcGatewayError("PI_BUSINESS_TURN_SIDECAR_MISSING")
        request_id = f"qa-core-pi-business-turn-{uuid4()}"
        request = (
            json.dumps(
                {
                    "id": request_id,
                    "type": "business_single_turn",
                    "outbound_domain": outbound_domain,
                    "question": normalized_question,
                }
            )
            + "\n"
        )
        tool_names = {str(item["name"]) for item in self._tool_registry.list_contracts()}
        completed = self._run_sidecar(
            sidecar,
            request,
            tool_bridge_socket=self._tool_bridge_socket(),
            model_config=self._model_config,
            timeout_seconds=_BUSINESS_TURN_TIMEOUT_SECONDS,
        )
        return _parse_business_turn_response(
            completed.stdout,
            expected_id=request_id,
            expected_model=self._model_config,
            outbound_domain=outbound_domain,
            allowed_tools=tool_names,
        )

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
        model_config: PiExternalModelConfig | None = None,
        timeout_seconds: float | None = None,
    ) -> subprocess.CompletedProcess[str]:
        try:
            completed = self._runner(
                ["node", str(sidecar)],
                input=request,
                text=True,
                capture_output=True,
                cwd=self._runtime_root,
                env=_sidecar_environment(
                    tool_bridge_socket=tool_bridge_socket,
                    model_config=model_config,
                ),
                timeout=timeout_seconds or self._timeout_seconds,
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
    return PiRpcGateway(
        tool_registry=tool_registry,
        model_config=pi_external_model_config_from_environment(),
    )


def pi_external_model_config_from_environment() -> PiExternalModelConfig | None:
    """读取 DeepSeek Pi 配置；密钥只存在当前进程环境，不进入配置对象。"""
    if os.getenv("QA_CORE_PI_EXTERNAL_MODEL_ENABLED", "false").strip().lower() != "true":
        return None
    if os.getenv("QA_CORE_EXTERNAL_AI_ENABLED", "false").strip().lower() != "true":
        raise PiRpcGatewayError("PI_EXTERNAL_MODEL_NOT_ENABLED")
    provider = os.getenv("QA_CORE_PI_MODEL_PROVIDER", "").strip().lower()
    model_id = os.getenv("QA_CORE_PI_MODEL_ID", "").strip()
    if provider != _DEEPSEEK_PROVIDER or model_id != _DEEPSEEK_MODEL_ID:
        raise PiRpcGatewayError("PI_EXTERNAL_MODEL_CONFIGURATION_INVALID")
    if _is_placeholder_secret(os.getenv("DEEPSEEK_API_KEY", "")):
        raise PiRpcGatewayError("PI_EXTERNAL_MODEL_CREDENTIAL_MISSING")
    return PiExternalModelConfig(provider=provider, model_id=model_id)


def _sidecar_environment(
    *,
    tool_bridge_socket: str | None = None,
    model_config: PiExternalModelConfig | None = None,
) -> dict[str, str]:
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
    if model_config is not None:
        api_key = os.getenv("DEEPSEEK_API_KEY", "")
        if _is_placeholder_secret(api_key):
            raise PiRpcGatewayError("PI_EXTERNAL_MODEL_CREDENTIAL_MISSING")
        environment["QA_CORE_PI_MODEL_PROVIDER"] = model_config.provider
        environment["QA_CORE_PI_MODEL_ID"] = model_config.model_id
        environment["DEEPSEEK_API_KEY"] = api_key
    return environment


def _is_placeholder_secret(value: str) -> bool:
    normalized = value.strip().lower()
    return not normalized or any(
        marker in normalized for marker in ("replace_with", "your_key", "sk-xxx", "示例")
    )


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


def _parse_synthetic_model_probe_response(
    stdout: str,
    *,
    expected_id: str,
    expected_model: PiExternalModelConfig,
) -> PiSyntheticModelProbe:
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
    if (
        message.get("id") != expected_id
        or message.get("type") != "response"
        or message.get("command") != "public_synthetic_model_probe"
        or message.get("success") is not True
        or not isinstance(data, dict)
        or data.get("provider") != expected_model.provider
        or data.get("modelId") != expected_model.model_id
        or data.get("responseConfirmed") is not True
        or not isinstance(data.get("events"), list)
        or any(not isinstance(item, str) for item in data["events"])
    ):
        raise PiRpcGatewayError("PI_RPC_RESPONSE_INVALID")
    trace = PiTurnTrace(allowed_tool_names=_MODEL_PROBE_ALLOWED_TOOLS)
    try:
        for event_type in data["events"]:
            trace.consume({"type": event_type})
    except PiTurnTraceError as error:
        raise PiRpcGatewayError("PI_MODEL_PROBE_EVENT_INVALID") from error
    summary = trace.summary()
    if summary.state != "settled" or summary.tool_call_count != 0:
        raise PiRpcGatewayError("PI_MODEL_PROBE_EVENT_INVALID")
    return PiSyntheticModelProbe(
        provider=expected_model.provider,
        model_id=expected_model.model_id,
        response_confirmed=True,
        turn_summary=summary,
    )


def _parse_business_turn_response(
    stdout: str,
    *,
    expected_id: str,
    expected_model: PiExternalModelConfig,
    outbound_domain: str,
    allowed_tools: set[str],
) -> PiBusinessTurnSummary:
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
    if (
        message.get("id") != expected_id
        or message.get("type") != "response"
        or message.get("command") != "business_single_turn"
        or message.get("success") is not True
        or not isinstance(data, dict)
        or data.get("provider") != expected_model.provider
        or data.get("modelId") != expected_model.model_id
        or data.get("outboundDomain") != outbound_domain
        or not isinstance(data.get("replyText"), str)
        or not data["replyText"].strip()
        or not isinstance(data.get("events"), list)
    ):
        raise PiRpcGatewayError("PI_RPC_RESPONSE_INVALID")
    allowed_tool_names = frozenset(allowed_tools)
    if not allowed_tool_names:
        raise PiRpcGatewayError("PI_BUSINESS_TURN_TOOLS_EMPTY")
    trace = PiTurnTrace(allowed_tool_names=allowed_tool_names)
    try:
        for raw_event in data["events"]:
            event = raw_event if isinstance(raw_event, dict) else {}
            event_type = event.get("type")
            if event_type in {"tool_execution_start", "tool_execution_end"}:
                trace.consume(
                    {
                        "type": event_type,
                        "toolCallId": event.get("toolCallId", ""),
                        "toolName": event.get("toolName", ""),
                        "isError": event.get("isError", False),
                    }
                )
            elif isinstance(event_type, str):
                trace.consume({"type": event_type})
            else:
                raise PiTurnTraceError("PI_TURN_EVENT_INVALID")
    except PiTurnTraceError as error:
        raise PiRpcGatewayError("PI_BUSINESS_TURN_EVENT_INVALID") from error
    summary = trace.summary()
    if summary.state != "settled":
        raise PiRpcGatewayError("PI_BUSINESS_TURN_EVENT_INVALID")
    return PiBusinessTurnSummary(
        provider=expected_model.provider,
        model_id=expected_model.model_id,
        outbound_domain=outbound_domain,
        reply_text=data["replyText"],
        turn_summary=summary,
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
