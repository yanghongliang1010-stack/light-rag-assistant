"""发布/知识库重新装载后，实际问答适配器必须使用新控制面。"""

import os
import unittest
from contextlib import ExitStack
from dataclasses import replace
from unittest.mock import patch
from uuid import uuid4

from app import main
from app.agent_runtime import AgentRuntimeRequest, runtime_from_environment
from app.mock_system import build_mock_system_services
from app.multi_agent_control_plane import (
    DefinitionState,
    LocalMultiAgentControlPlane,
    build_default_control_plane,
)
from app.multi_agent_recorder import InMemoryMultiAgentRunRecorder
from app.tool_registry import create_read_only_tool_registry


class RuntimeReloadTests(unittest.TestCase):
    def test_next_query_records_the_new_workflow_version_after_reload(self) -> None:
        for mode in ("multi_agent", "supervisor"):
            with self.subTest(mode=mode), ExitStack() as stack:
                stack.enter_context(
                    patch.dict(
                        os.environ,
                        {"QA_CORE_MULTI_AGENT_ENABLED": "true", "QA_CORE_AGENT_RUNTIME": mode},
                    )
                )
                for name in (
                    "agent_runtime",
                    "multi_agent_engine",
                    "multi_agent_supervisor_engine",
                    "release_gate_evaluator",
                    "multi_agent_control_plane",
                    "multi_agent_run_recorder",
                ):
                    stack.enter_context(patch.object(main, name, getattr(main, name)))
                for name in (
                    "pi_gateway",
                    "multi_agent_definition_store",
                    "release_governance_store",
                    "release_workflow_selector",
                    "agent_lifecycle_service",
                ):
                    stack.enter_context(patch.object(main, name, None))
                original = build_default_control_plane()
                original = LocalMultiAgentControlPlane(
                    agents=original.list_agents(),
                    workflows=tuple(
                        replace(item, state=DefinitionState.REGISTERED)
                        for item in original.list_workflows()
                    ),
                )
                mock = build_mock_system_services()
                stack.enter_context(patch.object(main, "structured_metrics", mock.retail_metrics))
                stack.enter_context(
                    patch.object(
                        main,
                        "pi_tool_registry",
                        create_read_only_tool_registry(
                            commerce=mock.commerce,
                            structured_metrics=mock.retail_metrics,
                            authorized_rag=mock.authorized_rag,
                        ),
                    )
                )
                main.multi_agent_control_plane = original
                recorder = InMemoryMultiAgentRunRecorder()
                main.multi_agent_run_recorder = recorder
                main._reload_engines()
                main.agent_runtime = runtime_from_environment(
                    main.assistant,
                    multi_agent_engine=main.multi_agent_engine,
                    supervisor_engine=main.multi_agent_supervisor_engine,
                )
                before = main.agent_runtime.run(
                    AgentRuntimeRequest(
                        session_id=str(uuid4()), question="比较 2026-01-14 与 2026-01-15 的销售额"
                    )
                )
                self.assertIsNotNone(before.result.agent_run_id)
                old = recorder.load_run(before.result.agent_run_id)
                main.multi_agent_control_plane = LocalMultiAgentControlPlane(
                    agents=original.list_agents(),
                    workflows=tuple(
                        replace(item, version="v2") for item in original.list_workflows()
                    ),
                )
                main._reload_engines()
                after = main.agent_runtime.run(
                    AgentRuntimeRequest(
                        session_id=str(uuid4()), question="比较 2026-01-14 与 2026-01-15 的销售额"
                    )
                )
                new = recorder.load_run(after.result.agent_run_id)
                self.assertEqual(old.workflow_version, "v1")
                self.assertEqual(new.workflow_version, "v2")
