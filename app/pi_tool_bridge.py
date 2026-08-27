"""Pi Extension 到 QA Core 只读工具注册表的本机 Unix Socket 桥接。"""

from __future__ import annotations

import json
import socketserver
import tempfile
from dataclasses import asdict
from pathlib import Path
from shutil import rmtree
from threading import Thread
from typing import Any, Mapping

from app.tool_registry import ToolAccessContext, ToolRegistry

_MAX_REQUEST_BYTES = 16 * 1024
_MAX_ID_LENGTH = 128
_SOCKET_FILE_NAME = "bridge.sock"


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

    def close(self) -> None:
        """关闭 socket 并移除仅本次 Pi 进程使用的临时目录。"""
        server = self._server
        thread = self._thread
        directory = self._directory
        self._server = None
        self._thread = None
        self._socket_path = None
        self._directory = None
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


class _BridgeRequestHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        request_id = ""
        try:
            raw_request = self.rfile.readline(_MAX_REQUEST_BYTES + 1)
            if not raw_request or len(raw_request) > _MAX_REQUEST_BYTES:
                raise ValueError("TOOL_BRIDGE_REQUEST_INVALID")
            request = _parse_request(raw_request)
            request_id = request["id"]
            result = self.server.tool_registry.execute(  # type: ignore[attr-defined]
                request["tool_name"],
                request["arguments"],
                context=ToolAccessContext(actor_role="owner", read_only=True),
            )
            response = {
                "id": request_id,
                "type": "tool_result",
                "result": asdict(result),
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
    if not isinstance(request, dict) or set(request) != {"id", "type", "tool_name", "arguments"}:
        raise ValueError("TOOL_BRIDGE_REQUEST_INVALID")
    request_id = request["id"]
    tool_name = request["tool_name"]
    arguments = request["arguments"]
    if (
        not isinstance(request_id, str)
        or not request_id
        or len(request_id) > _MAX_ID_LENGTH
        or not isinstance(tool_name, str)
        or not tool_name
        or request["type"] != "tool_call"
        or not isinstance(arguments, Mapping)
    ):
        raise ValueError("TOOL_BRIDGE_REQUEST_INVALID")
    return {"id": request_id, "tool_name": tool_name, "arguments": dict(arguments)}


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
