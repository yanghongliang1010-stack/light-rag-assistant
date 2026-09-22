# =============================================================================
# QA Core 模块说明：backend/tests/test_pi_tool_bridge.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Pi 本机工具桥接：协议、数据范围和 Node 客户端回归。"""

from __future__ import annotations

import json
import os
import socket
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from app.commerce import CommerceStore
from app.pi_tool_bridge import PiToolBridgeServer
from app.tool_registry import ToolAccessContext, create_read_only_tool_registry


class PiToolBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        (root / "products.json").write_text(
            '[{"product_id":"P1001","name":"商品一","price":9.9,"stock":8,'
            '"status":"In Stock","description":"not exposed"}]',
            encoding="utf-8",
        )
        (root / "orders.json").write_text("[]", encoding="utf-8")
        registry = create_read_only_tool_registry(
            commerce=CommerceStore(root), structured_metrics=None, authorized_rag=None
        )
        self.bridge = PiToolBridgeServer(registry)
        self.socket_path = self.bridge.start()
        self.policy_token = self.bridge.issue_policy(
            ToolAccessContext(
                actor_role="owner",
                read_only=True,
                agent_key="product-evidence",
                allowed_tool_names=frozenset({"get_product"}),
                policy_ref="test-policy",
                require_agent_policy=True,
            )
        )

    def tearDown(self) -> None:
        self.bridge.close()
        self.directory.cleanup()

    def test_bridge_uses_private_socket_and_only_server_side_policy_context(self) -> None:
        self.assertEqual(stat.S_IMODE(self.socket_path.stat().st_mode), 0o600)
        response = _request(
            self.socket_path,
            {
                "id": "bridge-test-1",
                "type": "tool_call",
                "tool_name": "get_product",
                "arguments": {"product_id": "P1001"},
                "policy_token": self.policy_token,
            },
        )
        self.assertEqual(response["id"], "bridge-test-1")
        self.assertTrue(response["result"]["success"])
        self.assertEqual(response["result"]["data"]["stock"], 8)
        self.assertNotIn("description", response["result"]["data"])

    def test_bridge_rejects_unknown_shape_before_registry_execution(self) -> None:
        response = _request(
            self.socket_path,
            {
                "id": "bridge-test-2",
                "type": "tool_call",
                "tool_name": "get_product",
                "arguments": {"product_id": "P1001"},
                "policy_token": self.policy_token,
                "actor_role": "owner",
            },
        )
        self.assertFalse(response["result"]["success"])
        self.assertEqual(response["result"]["error_code"], "TOOL_BRIDGE_REQUEST_INVALID")

    def test_node_client_calls_the_local_bridge(self) -> None:
        script = (
            Path(__file__).resolve().parent.parent
            / "pi-runtime"
            / "scripts"
            / "tool-bridge-smoke.mjs"
        )
        environment = {
            "PATH": os.environ.get("PATH", ""),
            "QA_CORE_PI_TOOL_BRIDGE_SOCKET": str(self.socket_path),
            "QA_CORE_PI_TOOL_POLICY_TOKEN": self.policy_token,
        }
        completed = subprocess.run(
            ["node", str(script)],
            capture_output=True,
            check=False,
            cwd=script.parent.parent,
            env=environment,
            text=True,
            timeout=10,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads(completed.stdout)
        self.assertTrue(result["success"])
        self.assertEqual(result["tool_name"], "get_product")
        self.assertEqual(result["data"]["product_id"], "P1001")

    def test_bridge_denies_unknown_or_revoked_policy_before_tool_execution(self) -> None:
        denied = _request(
            self.socket_path,
            {
                "id": "bridge-test-3",
                "type": "tool_call",
                "tool_name": "get_product",
                "arguments": {"product_id": "P1001"},
                "policy_token": "not-a-real-policy",
            },
        )
        self.assertEqual(denied["result"]["error_code"], "TOOL_BRIDGE_POLICY_DENIED")
        self.bridge.revoke_policy(self.policy_token)
        revoked = _request(
            self.socket_path,
            {
                "id": "bridge-test-4",
                "type": "tool_call",
                "tool_name": "get_product",
                "arguments": {"product_id": "P1001"},
                "policy_token": self.policy_token,
            },
        )
        self.assertEqual(revoked["result"]["error_code"], "TOOL_BRIDGE_POLICY_DENIED")


def _request(socket_path: Path, request: dict[str, object]) -> dict[str, object]:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(5)
        client.connect(str(socket_path))
        client.sendall((json.dumps(request) + "\n").encode())
        chunks: list[bytes] = []
        while True:
            chunk = client.recv(4_096)
            if not chunk:
                break
            chunks.append(chunk)
    return json.loads(b"".join(chunks).decode())


if __name__ == "__main__":
    unittest.main()
