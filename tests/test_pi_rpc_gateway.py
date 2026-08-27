"""Pi RPC Gateway 合同：只验证 get_state transport，不交付业务问题。"""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app.agent_runtime import AgentRuntimeRequest, AgentRuntimeUnavailable, PiRuntimeAdapter
from app.pi_rpc_gateway import (
    PiRpcGateway,
    PiRpcGatewayError,
    pi_gateway_from_environment,
)
from app.tool_registry import ToolRegistry


class PiRpcGatewayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.runtime_root = Path(self.directory.name)
        (self.runtime_root / "scripts").mkdir()
        (self.runtime_root / "scripts" / "rpc-gateway.mjs").write_text("// test", encoding="utf-8")

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_state_probe_uses_only_get_state_and_returns_safe_summary(self) -> None:
        captured: dict[str, object] = {}

        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            captured.update({"args": args, **kwargs})
            request = json.loads(str(kwargs["input"]))
            stdout = json.dumps(
                {
                    "id": request["id"],
                    "type": "response",
                    "command": "get_state",
                    "success": True,
                    "data": {
                        "modelConfigured": False,
                        "modelProvider": None,
                        "modelId": None,
                        "noBuiltinTools": True,
                        "noSession": True,
                        "offline": True,
                        "extensionLoaded": True,
                    },
                }
            )
            return subprocess.CompletedProcess(args[0], 0, stdout=f"{stdout}\n", stderr="")

        gateway = PiRpcGateway(runtime_root=self.runtime_root, runner=runner)
        state = gateway.get_state()

        self.assertFalse(state.model_configured)
        self.assertIsNone(state.model_provider)
        self.assertIsNone(state.model_id)
        self.assertTrue(state.no_builtin_tools)
        self.assertTrue(state.no_session)
        self.assertTrue(state.offline)
        self.assertTrue(state.extension_loaded)
        sent = json.loads(str(captured["input"]))
        self.assertEqual(sent["type"], "get_state")
        self.assertNotIn("question", sent)

    def test_state_probe_only_passes_a_tool_bridge_socket_when_registry_is_supplied(self) -> None:
        captured: dict[str, object] = {}

        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            captured.update({"args": args, **kwargs})
            request = json.loads(str(kwargs["input"]))
            stdout = json.dumps(
                {
                    "id": request["id"],
                    "type": "response",
                    "command": "get_state",
                    "success": True,
                    "data": {
                        "modelConfigured": False,
                        "modelProvider": None,
                        "modelId": None,
                        "noBuiltinTools": True,
                        "noSession": True,
                        "offline": True,
                        "extensionLoaded": True,
                    },
                }
            )
            return subprocess.CompletedProcess(args[0], 0, stdout=f"{stdout}\n", stderr="")

        gateway = PiRpcGateway(runtime_root=self.runtime_root, runner=runner)
        gateway.get_state()
        self.assertNotIn("QA_CORE_PI_TOOL_BRIDGE_SOCKET", captured["env"])

    def test_state_probe_creates_and_cleans_up_private_bridge_for_registry(self) -> None:
        captured: dict[str, object] = {}

        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            captured.update({"args": args, **kwargs})
            request = json.loads(str(kwargs["input"]))
            stdout = json.dumps(
                {
                    "id": request["id"],
                    "type": "response",
                    "command": "get_state",
                    "success": True,
                    "data": {
                        "modelConfigured": False,
                        "modelProvider": None,
                        "modelId": None,
                        "noBuiltinTools": True,
                        "noSession": True,
                        "offline": True,
                        "extensionLoaded": True,
                    },
                }
            )
            return subprocess.CompletedProcess(args[0], 0, stdout=f"{stdout}\n", stderr="")

        gateway = PiRpcGateway(
            runtime_root=self.runtime_root,
            runner=runner,
            tool_registry=ToolRegistry(),
        )
        gateway.get_state()
        socket_path = Path(captured["env"]["QA_CORE_PI_TOOL_BRIDGE_SOCKET"])
        self.assertTrue(socket_path.is_socket())
        gateway.close()
        self.assertFalse(socket_path.exists())

    def test_invalid_sidecar_response_is_rejected(self) -> None:
        gateway = PiRpcGateway(
            runtime_root=self.runtime_root,
            runner=Mock(return_value=subprocess.CompletedProcess([], 0, stdout="{}\n", stderr="")),
        )
        with self.assertRaisesRegex(PiRpcGatewayError, "PI_RPC_RESPONSE_INVALID"):
            gateway.get_state()

    def test_chat_is_not_enabled_before_tool_contract_exists(self) -> None:
        gateway = PiRpcGateway(
            runtime_root=self.runtime_root,
            runner=Mock(
                return_value=subprocess.CompletedProcess(
                    [],
                    0,
                    stdout=(
                        '{"id":"qa-core-pi-state-placeholder","type":"response","command":"get_state",'
                        '"success":true,"data":{"modelConfigured":false,"noBuiltinTools":true,'
                        '"modelProvider":null,"modelId":null,"noSession":true,"offline":true,'
                        '"extensionLoaded":true}}\n'
                    ),
                    stderr="",
                )
            ),
        )
        with patch("app.pi_rpc_gateway.uuid4", return_value="placeholder"):
            with self.assertRaisesRegex(PiRpcGatewayError, "PI_RUNTIME_CHAT_NOT_CONFIGURED"):
                gateway.run(AgentRuntimeRequest(session_id="session-1", question="测试问题"))

    def test_runtime_adapter_hides_gateway_detail(self) -> None:
        gateway = Mock()
        gateway.runtime_ref = "pi-rpc-sidecar-v1"
        gateway.run.side_effect = PiRpcGatewayError("private sidecar detail")
        with self.assertRaisesRegex(AgentRuntimeUnavailable, "PI_RUNTIME_UNAVAILABLE"):
            PiRuntimeAdapter(gateway).run(
                AgentRuntimeRequest(session_id="session-1", question="测试问题")
            )

    def test_model_preflight_returns_only_model_descriptor_and_runtime_boundaries(self) -> None:
        captured: dict[str, object] = {}

        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            captured.update({"args": args, **kwargs})
            request = json.loads(str(kwargs["input"]))
            stdout = json.dumps(
                {
                    "id": request["id"],
                    "type": "response",
                    "command": "get_state",
                    "success": True,
                    "data": {
                        "modelConfigured": True,
                        "modelProvider": "test-provider",
                        "modelId": "test-model-v1",
                        "noBuiltinTools": True,
                        "noSession": True,
                        "offline": True,
                        "extensionLoaded": True,
                    },
                }
            )
            return subprocess.CompletedProcess(args[0], 0, stdout=f"{stdout}\n", stderr="")

        state = PiRpcGateway(runtime_root=self.runtime_root, runner=runner).model_preflight()

        self.assertEqual(state.model_provider, "test-provider")
        self.assertEqual(state.model_id, "test-model-v1")
        sent = json.loads(str(captured["input"]))
        self.assertEqual(sent["type"], "get_state")
        self.assertNotIn("question", sent)

    def test_model_preflight_rejects_relaxed_runtime_boundary(self) -> None:
        response = {
            "id": "qa-core-pi-state-placeholder",
            "type": "response",
            "command": "get_state",
            "success": True,
            "data": {
                "modelConfigured": True,
                "modelProvider": "test-provider",
                "modelId": "test-model-v1",
                "noBuiltinTools": False,
                "noSession": True,
                "offline": True,
                "extensionLoaded": True,
            },
        }
        gateway = PiRpcGateway(
            runtime_root=self.runtime_root,
            runner=Mock(
                return_value=subprocess.CompletedProcess(
                    [], 0, stdout=json.dumps(response), stderr=""
                )
            ),
        )
        with patch("app.pi_rpc_gateway.uuid4", return_value="placeholder"):
            with self.assertRaisesRegex(PiRpcGatewayError, "PI_MODEL_PREFLIGHT_NOT_READY"):
                gateway.model_preflight()

    def test_state_probe_rejects_inconsistent_model_descriptor(self) -> None:
        response = {
            "id": "qa-core-pi-state-placeholder",
            "type": "response",
            "command": "get_state",
            "success": True,
            "data": {
                "modelConfigured": True,
                "modelProvider": None,
                "modelId": None,
                "noBuiltinTools": True,
                "noSession": True,
                "offline": True,
                "extensionLoaded": True,
            },
        }
        gateway = PiRpcGateway(
            runtime_root=self.runtime_root,
            runner=Mock(
                return_value=subprocess.CompletedProcess(
                    [], 0, stdout=json.dumps(response), stderr=""
                )
            ),
        )
        with patch("app.pi_rpc_gateway.uuid4", return_value="placeholder"):
            with self.assertRaisesRegex(PiRpcGatewayError, "PI_RPC_RESPONSE_INVALID"):
                gateway.get_state()

    def test_factory_only_creates_gateway_for_explicit_pi_mode(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(pi_gateway_from_environment())
        with patch.dict("os.environ", {"QA_CORE_AGENT_RUNTIME": "pi"}, clear=True):
            self.assertIsInstance(pi_gateway_from_environment(), PiRpcGateway)


if __name__ == "__main__":
    unittest.main()
