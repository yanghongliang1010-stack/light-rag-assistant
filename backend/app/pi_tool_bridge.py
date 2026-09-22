# =============================================================================
# QA Core 模块说明：backend/app/pi_tool_bridge.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Pi Extension 到 QA Core 只读工具注册表的本机 Unix Socket 桥接。"""

from __future__ import annotations

import json
import secrets
import socketserver
import tempfile
from dataclasses import dataclass
from pathlib import Path
from shutil import rmtree
from threading import Lock, Thread
from time import monotonic
from typing import Any, Mapping

from app.tool_registry import ToolAccessContext, ToolRegistry

_MAX_REQUEST_BYTES = 16 * 1024
_MAX_ID_LENGTH = 128
_MAX_POLICY_TOKEN_LENGTH = 128
_DEFAULT_POLICY_TTL_SECONDS = 90.0
_SOCKET_FILE_NAME = "bridge.sock"


@dataclass(frozen=True)
class _BridgePolicy:
    context: ToolAccessContext
    expires_at: float


class PiToolBridgeServer:
    """在私有临时目录提供单请求、只读的工具桥接。

    Pi Extension 只拿到 Unix Socket 路径，不能获得数据库、应用对象或权限上下文。
    每条连接只接受一个 JSONL 工具调用，调用身份与只读权限由服务端固定。
    """

    def __init__(self, tool_registry: ToolRegistry) -> None:
        self._tool_registry = tool_registry
        self._directory: Path | None = None
        self._socket_path: Path | None = None
        self._server: socketserver.ThreadingUnixStreamServer | None = None
        self._thread: Thread | None = None
        self._policy_lock = Lock()
        self._policies: dict[str, _BridgePolicy] = {}

    @property
    def socket_path(self) -> Path:
        if self._socket_path is None:
            raise RuntimeError("PI_TOOL_BRIDGE_NOT_STARTED")
        return self._socket_path

    def start(self) -> Path:
        """启动私有桥接并返回仅当前用户可访问的 socket 路径。"""
        if self._server is not None:
            return self.socket_path
        directory = Path(tempfile.mkdtemp(prefix="qcpi-", dir="/private/tmp"))
        directory.chmod(0o700)
        socket_path = directory / _SOCKET_FILE_NAME
        try:
            server = _BridgeUnixServer(str(socket_path), _BridgeRequestHandler)
            server.tool_registry = self._tool_registry
            server.policy_provider = self._consume_policy
            socket_path.chmod(0o600)
            thread = Thread(target=server.serve_forever, name="qa-core-pi-tool-bridge", daemon=True)
            thread.start()
        except Exception:
            rmtree(directory, ignore_errors=True)
            raise
        self._directory = directory
        self._socket_path = socket_path
        self._server = server
        self._thread = thread
        return socket_path

    def issue_policy(
        self, context: ToolAccessContext, *, ttl_seconds: float = _DEFAULT_POLICY_TTL_SECONDS
    ) -> str:
        """登记仅一轮 Pi sidecar 可使用的 Agent 策略令牌。"""
        if (
            not context.require_agent_policy
            or not context.agent_key
            or not context.policy_ref
            or context.allowed_tool_names is None
            or ttl_seconds <= 0
        ):
            raise ValueError("TOOL_BRIDGE_POLICY_INVALID")
        token = secrets.token_urlsafe(32)
        with self._policy_lock:
            self._purge_expired_locked()
            self._policies[token] = _BridgePolicy(
                context=context, expires_at=monotonic() + ttl_seconds
            )
        return token

    def revoke_policy(self, token: str) -> None:
        """无论 sidecar 成功、失败或超时，都主动销毁其一次性授权。"""
        with self._policy_lock:
            self._policies.pop(token, None)

    def _consume_policy(self, token: str) -> ToolAccessContext | None:
        if not token or len(token) > _MAX_POLICY_TOKEN_LENGTH:
            return None
        with self._policy_lock:
            self._purge_expired_locked()
            policy = self._policies.get(token)
            return policy.context if policy is not None else None

    def _purge_expired_locked(self) -> None:
        now = monotonic()
        for token, policy in tuple(self._policies.items()):
            if policy.expires_at <= now:
                del self._policies[token]

    def close(self) -> None:
        """关闭 socket 并移除仅本次 Pi 进程使用的临时目录。"""
        server = self._server
        thread = self._thread
        directory = self._directory
        self._server = None
        self._thread = None
        self._socket_path = None
        self._directory = None
        with self._policy_lock:
            self._policies.clear()
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=2)
        if directory is not None:
            rmtree(directory, ignore_errors=True)

    def __enter__(self) -> PiToolBridgeServer:
        self.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class _BridgeUnixServer(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    tool_registry: ToolRegistry
    policy_provider: Any


class _BridgeRequestHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        request_id = ""
        try:
            raw_request = self.rfile.readline(_MAX_REQUEST_BYTES + 1)
            if not raw_request or len(raw_request) > _MAX_REQUEST_BYTES:
                raise ValueError("TOOL_BRIDGE_REQUEST_INVALID")
            request = _parse_request(raw_request)
            request_id = request["id"]
            context = self.server.policy_provider(request["policy_token"])  # type: ignore[attr-defined]
            if context is None:
                response = _failure_response(request_id, "TOOL_BRIDGE_POLICY_DENIED")
                self.wfile.write(
                    (
                        json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n"
                    ).encode()
                )
                return
            result = self.server.tool_registry.execute(  # type: ignore[attr-defined]
                request["tool_name"], request["arguments"], context=context
            )
            response = {
                "id": request_id,
                "type": "tool_result",
                # ToolResult 的进程内证据不能离开本机受控编排进程。
                "result": result.public_payload(),
            }
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError):
            response = _failure_response(request_id, "TOOL_BRIDGE_REQUEST_INVALID")
        except Exception:
            response = _failure_response(request_id, "TOOL_BRIDGE_UNAVAILABLE")
        self.wfile.write(
            (json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        )


def _parse_request(raw_request: bytes) -> dict[str, Any]:
    decoded = raw_request.decode("utf-8")
    request = json.loads(decoded)
    if not isinstance(request, dict) or set(request) != {
        "id",
        "type",
        "tool_name",
        "arguments",
        "policy_token",
    }:
        raise ValueError("TOOL_BRIDGE_REQUEST_INVALID")
    request_id = request["id"]
    tool_name = request["tool_name"]
    arguments = request["arguments"]
    policy_token = request["policy_token"]
    if (
        not isinstance(request_id, str)
        or not request_id
        or len(request_id) > _MAX_ID_LENGTH
        or not isinstance(tool_name, str)
        or not tool_name
        or request["type"] != "tool_call"
        or not isinstance(arguments, Mapping)
        or not isinstance(policy_token, str)
        or not policy_token
        or len(policy_token) > _MAX_POLICY_TOKEN_LENGTH
    ):
        raise ValueError("TOOL_BRIDGE_REQUEST_INVALID")
    return {
        "id": request_id,
        "tool_name": tool_name,
        "arguments": dict(arguments),
        "policy_token": policy_token,
    }


def _failure_response(request_id: str, error_code: str) -> dict[str, object]:
    return {
        "id": request_id,
        "type": "tool_result",
        "result": {
            "success": False,
            "tool_name": "",
            "error_code": error_code,
        },
    }
