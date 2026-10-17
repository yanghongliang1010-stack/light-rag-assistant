# =============================================================================
# QA Core 模块说明：backend/tests/test_api.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import asyncio
import os
import tempfile
import unittest
from datetime import UTC, date, datetime
from pathlib import Path
from threading import Event
from unittest.mock import patch

os.environ["RAG_PROVIDER"] = "local"
os.environ["QA_CORE_CATALOG_SOURCE"] = "bundled"

import app.main as main_module
import httpx
from app.auth_bootstrap import metadata
from app.authorized_rag import RagEvidence
from app.knowledge_chunking import ChunkingConfig
from app.knowledge_store import (
    KnowledgeBasePublication,
    KnowledgeBasePublisher,
    KnowledgeBaseVersionSummary,
    KnowledgeDocumentInput,
    KnowledgeDocumentSummary,
    KnowledgeStoreError,
)
from app.main import (
    ai_metrics_snapshot,
    api_metrics_snapshot,
    app,
    cancel_chat_stream,
    chat,
    check_knowledge_duplicates,
    clear_chat_memory,
    get_order,
    get_product,
    health,
    health_live,
    health_ready,
    import_metrics_snapshot,
    list_agent_definitions,
    list_knowledge_bases,
    list_workflow_definitions,
    multi_agent_platform_status,
    preview_agent_plan,
    publish_knowledge_base,
    system_status,
)
from app.readiness import _pilot_redis_component
from app.retrieval import SearchResult
from app.routing import Intent, RouteDecision
from app.schemas import (
    AgentPlanPreviewRequest,
    ChatRequest,
    DependencyStatusResponse,
    KnowledgeBasePublishRequest,
    KnowledgeDuplicateCheckRequest,
)
from app.service import AssistantResult
from app.structured_metrics import MetricEvidence
from fastapi import HTTPException, Response
from sqlalchemy import create_engine


class ApiTests(unittest.TestCase):
    def test_versioned_health_route_is_registered(self) -> None:
        paths = {route.path for route in app.routes}
        self.assertIn("/api/v1/health", paths)
        self.assertIn("/api/v1/health/live", paths)
        self.assertIn("/api/v1/health/ready", paths)
        self.assertIn("/ready", paths)
        self.assertIn("/api/v1/chat", paths)
        self.assertIn("/api/v1/chat/stream", paths)
        self.assertIn("/api/v1/chat/streams/{client_turn_id}/cancel", paths)
        self.assertIn("/api/v1/knowledge-bases", paths)
        self.assertIn("/api/v1/knowledge-bases/duplicates", paths)
        self.assertIn("/api/v1/agents/platform", paths)
        self.assertIn("/api/v1/agents", paths)
        self.assertIn("/api/v1/workflows", paths)
        self.assertIn("/api/v1/agent-plans/preview", paths)

    def test_multi_agent_control_plane_exposes_safe_versioned_contracts(self) -> None:
        platform = multi_agent_platform_status()
        agents = list_agent_definitions()
        workflows = list_workflow_definitions()

        self.assertEqual(platform.control_plane_state, "ready")
        self.assertEqual(platform.workflow_execution_state, "disabled")
        self.assertEqual(platform.active_runtime, "qa_core")
        self.assertEqual(platform.run_recording_state, "disabled")
        self.assertEqual(len(agents), 13)
        self.assertEqual(len(workflows), 9)
        self.assertEqual(platform.registered_skill_count, 26)
        self.assertEqual(platform.registered_tool_count, 11)
        self.assertTrue(all(len(agent.skill_names) == 2 for agent in agents))
        self.assertTrue(all(len(agent.skills) == 2 for agent in agents))
        self.assertTrue(
            all(agent.skill_names == [skill.name for skill in agent.skills] for agent in agents)
        )
        self.assertTrue(
            all(
                skill.source_path.startswith(f"agent_skills/{agent.agent_key}/")
                for agent in agents
                for skill in agent.skills
            )
        )
        serialized = "".join(item.model_dump_json() for item in (*agents, *workflows))
        self.assertNotIn("prompt", serialized.lower())
        self.assertNotIn("question", serialized.lower())
        self.assertTrue(all(not agent.can_write for agent in agents))

    def test_agent_plan_preview_does_not_echo_question_or_execute_workflow(self) -> None:
        sensitive_marker = "PRIVATE-QUESTION-MARKER"
        response = preview_agent_plan(
            AgentPlanPreviewRequest(
                question=f"查询 2026-09-01 的销售额 {sensitive_marker}",
            )
        )

        self.assertEqual(response.route_intent, "structured_metric")
        self.assertEqual(response.workflow_key, "structured-evidence")
        self.assertEqual(response.execution_mode, "fixed_graph_preview")
        self.assertNotIn(sensitive_marker, response.model_dump_json())

    def test_knowledge_base_list_returns_registration_summary_without_text(self) -> None:
        request = type("RequestStub", (), {})()
        publisher = unittest.mock.Mock()
        publisher.list_versions.return_value = (
            KnowledgeBaseVersionSummary(
                knowledge_base_version_id="00000000-0000-4000-8000-000000000099",
                version_key="kb-operations-v1",
                visibility_state="published",
                published_at=None,
                retired_at=None,
                documents=(
                    KnowledgeDocumentSummary(
                        source_name="after-sales-policy-v1",
                        document_kind="POLICY",
                        authorization_scope_ref="operations-local-use-v1",
                    ),
                ),
            ),
        )

        with patch("app.main.knowledge_publisher", publisher):
            response = list_knowledge_bases(request)

        self.assertEqual(response[0].version_key, "kb-operations-v1")
        self.assertEqual(response[0].documents[0].source_name, "after-sales-policy-v1")
        self.assertNotIn("text", response[0].model_dump_json())

    def test_knowledge_base_publish_returns_only_version_summary(self) -> None:
        request = type(
            "RequestStub",
            (),
            {"cookies": {"qa_core_csrf": "csrf-token"}, "headers": {"X-CSRF-Token": "csrf-token"}},
        )()
        publisher = unittest.mock.Mock()
        publisher.publish.return_value = KnowledgeBasePublication(
            knowledge_base_version_id="00000000-0000-4000-8000-000000000099",
            version_key="kb-operations-v1",
            document_count=1,
            index_manifest_sha256="a" * 64,
            chunking_config=ChunkingConfig(
                parent_chunk_size=900,
                child_chunk_size=180,
                child_chunk_overlap=36,
            ),
        )
        payload = KnowledgeBasePublishRequest(
            version_key="kb-operations-v1",
            chunking_config={
                "parent_chunk_size": 900,
                "child_chunk_size": 180,
                "child_chunk_overlap": 36,
            },
            documents=[
                {
                    "source_name": "after-sales-policy-v1",
                    "document_kind": "POLICY",
                    "text": "签收后七天内可以申请退货。",
                    "authorization_scope_ref": "operations-local-use-v1",
                }
            ],
        )

        with patch("app.main.knowledge_publisher", publisher):
            response = publish_knowledge_base(request, payload)

        self.assertEqual(response.version_key, "kb-operations-v1")
        self.assertEqual(response.document_count, 1)
        self.assertEqual(response.chunking_config.parent_chunk_size, 900)
        self.assertEqual(response.chunking_config.child_chunk_size, 180)
        self.assertEqual(response.chunking_config.child_chunk_overlap, 36)
        self.assertEqual(
            publisher.publish.call_args.kwargs["chunking_config"].parent_chunk_size, 900
        )
        self.assertEqual(
            publisher.publish.call_args.kwargs["chunking_config"].child_chunk_overlap, 36
        )
        self.assertNotIn("text", response.model_dump())

    def test_knowledge_base_publish_accepts_authorized_multimodal_blocks(self) -> None:
        request = type(
            "RequestStub",
            (),
            {"cookies": {"qa_core_csrf": "csrf-token"}, "headers": {"X-CSRF-Token": "csrf-token"}},
        )()
        publisher = unittest.mock.Mock()
        publisher.publish.return_value = KnowledgeBasePublication(
            knowledge_base_version_id="00000000-0000-4000-8000-000000000098",
            version_key="kb-multimodal-v1",
            document_count=1,
            index_manifest_sha256="b" * 64,
        )
        payload = KnowledgeBasePublishRequest(
            version_key="kb-multimodal-v1",
            documents=[
                {
                    "source_name": "public-operation-material-v1",
                    "document_kind": "SOP",
                    "authorization_scope_ref": "operations-local-use-v1",
                    "content_blocks": [
                        {
                            "kind": "image",
                            "title": "冷链标签",
                            "text": "蓝色标签表示冷链商品。",
                            "asset_ref": "media-public-synthetic-cold-chain-v1",
                        }
                    ],
                }
            ],
        )

        with patch("app.main.knowledge_publisher", publisher):
            response = publish_knowledge_base(request, payload)

        submitted = publisher.publish.call_args.kwargs["documents"][0]
        self.assertEqual(response.version_key, "kb-multimodal-v1")
        self.assertEqual(submitted.text, "")
        self.assertEqual(submitted.content_blocks[0].kind, "image")
        self.assertEqual(
            submitted.content_blocks[0].asset_ref, "media-public-synthetic-cold-chain-v1"
        )

    def test_knowledge_base_publish_hides_internal_validation_reason(self) -> None:
        request = type(
            "RequestStub",
            (),
            {"cookies": {"qa_core_csrf": "csrf-token"}, "headers": {"X-CSRF-Token": "csrf-token"}},
        )()
        publisher = unittest.mock.Mock()
        publisher.publish.side_effect = KnowledgeStoreError("KNOWLEDGE_DOCUMENT_SOURCE_DUPLICATED")
        payload = KnowledgeBasePublishRequest(
            version_key="kb-operations-v1",
            documents=[
                {
                    "source_name": "after-sales-policy-v1",
                    "document_kind": "POLICY",
                    "text": "规则。",
                    "authorization_scope_ref": "operations-local-use-v1",
                }
            ],
        )

        with (
            patch("app.main.knowledge_publisher", publisher),
            self.assertRaises(HTTPException) as context,
        ):
            publish_knowledge_base(request, payload)

        self.assertEqual(context.exception.status_code, 400)
        self.assertNotIn("DUPLICATED", str(context.exception.detail))

    def test_knowledge_duplicate_check_returns_only_submitted_source_names(self) -> None:
        request = type(
            "RequestStub",
            (),
            {"cookies": {"qa_core_csrf": "csrf-token"}, "headers": {"X-CSRF-Token": "csrf-token"}},
        )()
        publisher = unittest.mock.Mock()
        publisher.find_duplicate_document_source_names.return_value = ("uploaded-policy-v1",)
        payload = KnowledgeDuplicateCheckRequest(
            documents=[
                {
                    "source_name": "uploaded-policy-v1",
                    "document_kind": "POLICY",
                    "text": "签收后七天内可以申请退货。",
                    "authorization_scope_ref": "policy-local-use-v1",
                }
            ]
        )

        with patch("app.main.knowledge_publisher", publisher):
            response = check_knowledge_duplicates(request, payload)

        self.assertEqual(response.duplicate_source_names, ["uploaded-policy-v1"])
        self.assertNotIn("md5", response.model_dump_json().lower())

    def test_knowledge_base_publish_returns_duplicate_content_notice_without_md5(self) -> None:
        request = type(
            "RequestStub",
            (),
            {"cookies": {"qa_core_csrf": "csrf-token"}, "headers": {"X-CSRF-Token": "csrf-token"}},
        )()
        publisher = unittest.mock.Mock()
        publisher.publish.side_effect = KnowledgeStoreError("KNOWLEDGE_DOCUMENT_CONTENT_DUPLICATED")
        payload = KnowledgeBasePublishRequest(
            version_key="kb-operations-v2",
            documents=[
                {
                    "source_name": "after-sales-policy-v2",
                    "document_kind": "POLICY",
                    "text": "签收后七天内可以申请退货。",
                    "authorization_scope_ref": "operations-local-use-v1",
                }
            ],
        )

        with (
            patch("app.main.knowledge_publisher", publisher),
            self.assertRaises(HTTPException) as context,
        ):
            publish_knowledge_base(request, payload)

        self.assertEqual(context.exception.status_code, 400)
        self.assertIn("上传文件或内容已经存在", str(context.exception.detail))
        self.assertNotIn("md5", str(context.exception.detail).lower())

    def test_duplicate_check_and_publish_both_block_existing_content(self) -> None:
        """预检只改善体验；正式发布仍须在同一受控存储内再次拒绝重复内容。"""
        with tempfile.TemporaryDirectory() as directory:
            engine = create_engine(f"sqlite:///{Path(directory) / 'knowledge.sqlite3'}")
            metadata.create_all(engine)
            publisher = KnowledgeBasePublisher(engine)
            publisher.publish(
                version_key="kb-existing-v1",
                documents=(
                    KnowledgeDocumentInput(
                        source_name="existing-return-policy-v1",
                        document_kind="POLICY",
                        text="签收后七天内可以申请退货。",
                        authorization_scope_ref="policy-local-use-v1",
                    ),
                ),
                now=datetime(2026, 9, 21, tzinfo=UTC),
            )
            request = type(
                "RequestStub",
                (),
                {
                    "cookies": {"qa_core_csrf": "csrf-token"},
                    "headers": {"X-CSRF-Token": "csrf-token"},
                },
            )()
            duplicate_document = {
                "source_name": "uploaded-return-policy-v1",
                "document_kind": "POLICY",
                "text": "  签收后七天内可以申请退货。  ",
                "authorization_scope_ref": "policy-local-use-v1",
            }

            with patch("app.main.knowledge_publisher", publisher):
                precheck = check_knowledge_duplicates(
                    request,
                    KnowledgeDuplicateCheckRequest(documents=[duplicate_document]),
                )
                with self.assertRaises(HTTPException) as context:
                    publish_knowledge_base(
                        request,
                        KnowledgeBasePublishRequest(
                            version_key="kb-duplicate-v1",
                            documents=[duplicate_document],
                        ),
                    )
            engine.dispose()

        self.assertEqual(precheck.duplicate_source_names, ["uploaded-return-policy-v1"])
        self.assertEqual(context.exception.status_code, 400)
        self.assertIn("上传文件或内容已经存在", str(context.exception.detail))
        self.assertNotIn("md5", str(context.exception.detail).lower())

    def test_health_response_does_not_require_llm(self) -> None:
        response = health()
        self.assertEqual(response.status, "ok")
        self.assertFalse(response.llm_required)

    def test_liveness_only_reports_process_response(self) -> None:
        response = asyncio.run(health_live())
        self.assertEqual(response.status, "ok")
        self.assertEqual(response.service, "nes-ai-qa-core")

    def test_api_metrics_snapshot_is_registered_and_contains_no_business_detail(self) -> None:
        paths = {route.path for route in app.routes}
        self.assertIn("/api/v1/system/metrics/api", paths)
        response = api_metrics_snapshot()
        self.assertIn("total_requests", response)
        self.assertNotIn("question", response)

    def test_ai_metrics_snapshot_is_registered_and_contains_no_query_content(self) -> None:
        paths = {route.path for route in app.routes}
        self.assertIn("/api/v1/system/metrics/ai", paths)
        response = ai_metrics_snapshot()
        self.assertIn("rag_no_result_count", response)
        self.assertNotIn("question", response)
        self.assertNotIn("document", response)

    def test_import_metrics_requires_the_configured_import_database(self) -> None:
        with patch("app.main.import_admission", None), self.assertRaises(HTTPException) as context:
            import_metrics_snapshot()
        self.assertEqual(context.exception.status_code, 503)

    def test_system_status_does_not_claim_public_demo_is_business_data(self) -> None:
        with patch("app.main.structured_metrics", None):
            response = system_status()
        self.assertEqual(response.data_mode, "public_synthetic_demo")
        self.assertIsNone(response.data_date)
        self.assertIsNone(response.data_batch)
        self.assertTrue(response.degraded)

    def test_system_status_reports_only_published_pilot_version_metadata(self) -> None:
        metrics = unittest.mock.Mock(engine=object(), source_system="approved-source")
        with (
            patch("app.main.structured_metrics", metrics),
            patch(
                "app.main.resolve_current_published_data_version",
                return_value={
                    "version_key": "pilot-version-v2",
                    "data_date_start": date(2026, 9, 1),
                    "data_date_end": date(2026, 9, 2),
                },
            ),
        ):
            response = system_status()
        self.assertEqual(response.data_mode, "pilot_published_data")
        self.assertEqual(response.data_date, "2026-09-01 至 2026-09-02")
        self.assertEqual(response.data_batch, "pilot-version-v2")
        self.assertFalse(response.degraded)

    def test_system_status_never_uses_candidate_or_missing_pilot_version(self) -> None:
        metrics = unittest.mock.Mock(engine=object(), source_system="approved-source")
        with (
            patch("app.main.structured_metrics", metrics),
            patch("app.main.resolve_current_published_data_version", return_value=None),
        ):
            response = system_status()
        self.assertEqual(response.data_mode, "pilot_no_published_data")
        self.assertTrue(response.degraded)
        self.assertIsNone(response.data_batch)

    def test_test_environment_is_ready_only_for_public_demo(self) -> None:
        with patch.dict(os.environ, {"QA_CORE_ENV": "test"}, clear=True):
            response = health_ready(Response())
        self.assertEqual(response.status, "ready")
        self.assertEqual(response.profile, "public_demo")
        self.assertEqual(response.components[0].name, "public_demo")

    def test_pilot_readiness_rejects_missing_operations_dependencies(self) -> None:
        with patch.dict(os.environ, {"QA_CORE_ENV": "pilot"}, clear=True):
            response = health_ready(Response())
        self.assertEqual(response.status, "not_ready")
        self.assertEqual(response.profile, "pilot_operations")
        self.assertEqual(response.components[0].state, "UNAVAILABLE")
        self.assertEqual(response.components[1].state, "UNAVAILABLE")

    def test_pilot_readiness_requires_worker_when_database_and_redis_pass(self) -> None:
        database = DependencyStatusResponse(
            name="database",
            state="READY",
            required=True,
            reason="safe test database readiness",
        )
        broker = DependencyStatusResponse(
            name="redis",
            state="READY",
            required=True,
            reason="safe test redis readiness",
        )
        with (
            patch.dict(os.environ, {"QA_CORE_ENV": "pilot"}, clear=True),
            patch("app.readiness._pilot_database_component", return_value=database),
            patch("app.readiness._pilot_redis_component", return_value=broker),
            patch(
                "app.readiness.get_mixed_model_settings", side_effect=RuntimeError("not configured")
            ),
        ):
            response = health_ready(Response())
        self.assertEqual(response.status, "not_ready")
        self.assertEqual(response.profile, "pilot_operations")
        self.assertEqual(response.components[0].state, "READY")
        self.assertEqual(response.components[1].state, "READY")
        self.assertEqual(response.components[2].name, "worker")
        self.assertEqual(response.components[2].state, "NOT_VERIFIED")
        self.assertEqual(response.components[3].name, "external_ai")
        self.assertEqual(response.components[3].state, "DISABLED_BY_POLICY")

    def test_pilot_readiness_probes_database_and_redis_concurrently(self) -> None:
        database_started = Event()
        redis_started = Event()

        def database_probe() -> DependencyStatusResponse:
            database_started.set()
            if not redis_started.wait(timeout=0.2):
                return DependencyStatusResponse(
                    name="database",
                    state="UNAVAILABLE",
                    required=True,
                    reason="test probe ran serially",
                )
            return DependencyStatusResponse(
                name="database", state="READY", required=True, reason="test database ready"
            )

        def redis_probe() -> DependencyStatusResponse:
            redis_started.set()
            if not database_started.wait(timeout=0.2):
                return DependencyStatusResponse(
                    name="redis",
                    state="UNAVAILABLE",
                    required=True,
                    reason="test probe ran serially",
                )
            return DependencyStatusResponse(
                name="redis", state="READY", required=True, reason="test redis ready"
            )

        with (
            patch.dict(os.environ, {"QA_CORE_ENV": "pilot"}, clear=True),
            patch("app.readiness._pilot_database_component", side_effect=database_probe),
            patch("app.readiness._pilot_redis_component", side_effect=redis_probe),
            patch("app.readiness.worker_heartbeat_age_seconds", return_value=10),
        ):
            response = health_ready(Response())
        self.assertEqual(response.status, "ready")
        self.assertEqual(
            [component.state for component in response.components[:2]], ["READY", "READY"]
        )

    def test_pilot_readiness_reports_approved_external_ai_without_calling_it(self) -> None:
        database = DependencyStatusResponse(
            name="database", state="READY", required=True, reason="safe test database readiness"
        )
        broker = DependencyStatusResponse(
            name="redis", state="READY", required=True, reason="safe test redis readiness"
        )
        with (
            patch.dict(os.environ, {"QA_CORE_ENV": "pilot"}, clear=True),
            patch("app.readiness._pilot_database_component", return_value=database),
            patch("app.readiness._pilot_redis_component", return_value=broker),
            patch(
                "app.readiness.get_mixed_model_settings",
                return_value={"MODEL_RUNTIME_MODE": "EXTERNAL_MODEL_APPROVED"},
            ),
        ):
            response = health_ready(Response())
        self.assertEqual(response.components[3].state, "NOT_VERIFIED")
        self.assertIn("DeepSeek", response.components[3].reason)

    def test_pilot_readiness_not_ready_when_redis_probe_fails(self) -> None:
        database = DependencyStatusResponse(
            name="database",
            state="READY",
            required=True,
            reason="safe test database readiness",
        )
        broker = DependencyStatusResponse(
            name="redis",
            state="UNAVAILABLE",
            required=True,
            reason="safe test redis unavailability",
        )
        with (
            patch.dict(os.environ, {"QA_CORE_ENV": "pilot"}, clear=True),
            patch("app.readiness._pilot_database_component", return_value=database),
            patch("app.readiness._pilot_redis_component", return_value=broker),
        ):
            response = health_ready(Response())
        self.assertEqual(response.status, "not_ready")
        self.assertEqual(response.profile, "pilot_operations")

    def test_pilot_redis_probe_is_ready_when_ping_succeeds(self) -> None:
        class _FakeRedisClient:
            def ping(self) -> bool:
                return True

            def close(self) -> None:
                return None

        with (
            patch.dict(
                os.environ,
                {"QA_CORE_REDIS_URL": "redis://127.0.0.1:16379/0"},
                clear=True,
            ),
            patch("app.readiness.redis.Redis.from_url", return_value=_FakeRedisClient()),
        ):
            component = _pilot_redis_component()
        self.assertEqual(component.state, "READY")
        self.assertTrue(component.required)

    def test_pilot_redis_probe_is_unavailable_when_ping_fails(self) -> None:
        class _FakeRedisClient:
            def ping(self) -> bool:
                raise RuntimeError("connection refused")

            def close(self) -> None:
                return None

        with (
            patch.dict(
                os.environ,
                {"QA_CORE_REDIS_URL": "redis://127.0.0.1:16379/0"},
                clear=True,
            ),
            patch("app.readiness.redis.Redis.from_url", return_value=_FakeRedisClient()),
        ):
            component = _pilot_redis_component()
        self.assertEqual(component.state, "UNAVAILABLE")
        self.assertTrue(component.required)

    def test_unknown_environment_is_not_ready(self) -> None:
        with patch.dict(os.environ, {"QA_CORE_ENV": "staging"}, clear=True):
            response = health_ready(Response())
        self.assertEqual(response.status, "not_ready")
        self.assertEqual(response.profile, "invalid_environment")

    def test_legacy_routes_are_kept(self) -> None:
        paths = {route.path for route in app.routes}
        self.assertIn("/health", paths)
        self.assertIn("/ready", paths)
        self.assertIn("/chat", paths)
        self.assertIn("/documents", paths)

    def test_product_endpoint_is_readonly(self) -> None:
        response = get_product("P1001")
        self.assertEqual(response.name, "轻羽降噪耳机")

    def test_unknown_product_returns_404(self) -> None:
        with self.assertRaises(HTTPException) as context:
            get_product("P9999")
        self.assertEqual(context.exception.status_code, 404)

    def test_order_endpoint_returns_mock_order(self) -> None:
        response = get_order("ORD-10001")
        self.assertEqual(response.status, "运输中")

    def test_chat_response_exposes_route_and_session(self) -> None:
        response = chat(ChatRequest(session_id="api-test", question="P1001 商品多少钱？"))
        self.assertEqual(response.intent, "product_query")
        self.assertEqual(response.session_id, "api-test")
        self.assertEqual(response.tool_name, "get_product")
        self.assertEqual(response.agent_runtime, "qa_core")
        self.assertEqual(response.agent_runtime_ref, "qa-core-native-v1")

    def test_response_cache_reuses_only_same_scope_independent_question(self) -> None:
        main_module.query_response_cache.clear()
        original_run = main_module.agent_runtime.run
        with patch.object(main_module.agent_runtime, "run", wraps=original_run) as run:
            first = main_module._run_chat_request(
                ChatRequest(session_id="cache-first", question="P1001 商品多少钱？"),
                cache_scope="owner-a",
            )
            second = main_module._run_chat_request(
                ChatRequest(session_id="cache-second", question="P1001 商品多少钱？"),
                cache_scope="owner-a",
            )

        self.assertEqual((first.cache_status, second.cache_status), ("miss", "hit"))
        self.assertEqual(run.call_count, 1)
        self.assertEqual(second.session_id, "cache-second")
        self.assertEqual(second.execution_id, None)
        self.assertEqual(second.agent_run_id, None)
        self.assertEqual(second.session_context.entity_id, "P1001")

    def test_response_cache_never_reuses_contextual_question_or_crosses_actor_scope(self) -> None:
        main_module.query_response_cache.clear()
        original_run = main_module.agent_runtime.run
        with patch.object(main_module.agent_runtime, "run", wraps=original_run) as run:
            first = main_module._run_chat_request(
                ChatRequest(session_id="cache-context", question="P1001 商品多少钱？"),
                cache_scope="owner-a",
            )
            follow_up = main_module._run_chat_request(
                ChatRequest(session_id="cache-context", question="它多少钱？"),
                cache_scope="owner-a",
            )
            other_actor = main_module._run_chat_request(
                ChatRequest(session_id="cache-other", question="P1001 商品多少钱？"),
                cache_scope="owner-b",
            )

        self.assertEqual(first.cache_status, "miss")
        self.assertEqual(follow_up.cache_status, "bypassed")
        self.assertIn("P1001", follow_up.resolved_question)
        self.assertEqual(other_actor.cache_status, "miss")
        self.assertEqual(run.call_count, 3)

    def test_chat_stream_returns_real_sse_status_and_safe_final_contract(self) -> None:
        async def request_stream() -> httpx.Response:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                return await client.post(
                    "/api/v1/chat/stream",
                    json={
                        "question": "P1001 商品多少钱？",
                        "session_id": "api-stream",
                        "client_turn_id": "0cfdc8a6-d4b0-40ba-8e48-a3e7cc9edb2d",
                    },
                )

        response = asyncio.run(request_stream())
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/event-stream"))
        self.assertIn("event: accepted", response.text)
        self.assertIn("event: complete", response.text)
        self.assertIn('"intent":"product_query"', response.text)
        self.assertNotIn("思维链", response.text)

    def test_chat_stream_cancel_is_idempotent_and_only_sets_in_memory_signal(self) -> None:
        turn_id = "e4d68c18-3411-4212-8d0f-1d9d77d2ae5e"
        cancellation = Event()
        request = type("RequestStub", (), {"cookies": {}, "headers": {}})()
        stream_key = ("local-unauthenticated", turn_id)
        with main_module._active_chat_streams_lock:
            main_module._active_chat_streams[stream_key] = cancellation
        try:
            with patch("app.main.auth_service", None):
                response = cancel_chat_stream(turn_id, request)
                repeated = cancel_chat_stream(turn_id, request)
            self.assertEqual(response.status_code, 204)
            self.assertEqual(repeated.status_code, 204)
            self.assertTrue(cancellation.is_set())
        finally:
            with main_module._active_chat_streams_lock:
                main_module._active_chat_streams.pop(stream_key, None)

    def test_chat_exposes_safe_context_and_routes_product_analysis_followup(self) -> None:
        first = chat(
            ChatRequest(
                session_id="api-product-analysis-context",
                question="分析 P1001 怎么卖得更好",
            )
        )
        second = chat(
            ChatRequest(session_id="api-product-analysis-context", question="下一步怎么优化？")
        )

        self.assertEqual(first.intent, "product_analysis")
        self.assertEqual(first.session_context.entity_id, "P1001")
        self.assertEqual(first.session_context.active_intent, "product_analysis")
        self.assertEqual(second.intent, "product_analysis")
        self.assertIn("P1001", second.resolved_question)
        self.assertEqual(second.session_context.entity_type, "product")
        self.assertNotIn("sales", second.memory_facts)

    def test_clear_chat_memory_removes_only_short_term_context(self) -> None:
        chat(ChatRequest(session_id="memory-clear", question="查询 P1001"))
        request = type("RequestStub", (), {"cookies": {}, "headers": {}})()

        with patch("app.main.auth_service", None):
            response = clear_chat_memory("memory-clear", request)

        self.assertTrue(response.cleared)
        self.assertEqual(response.session_id, "memory-clear")

    def test_chat_exposes_controlled_unavailable_reason_code(self) -> None:
        response = chat(ChatRequest(session_id="api-test", question="现在实时库存是多少"))
        self.assertEqual(response.intent, "unavailable")
        self.assertEqual(response.routing_reason_code, "MISSING_INVENTORY_SNAPSHOT")
        self.assertEqual(response.answer_mode, "evidence_unavailable")
        self.assertEqual(response.degraded_reason, "MISSING_INVENTORY_SNAPSHOT")

    def test_chat_returns_metric_formula_dates_and_data_version_evidence(self) -> None:
        metric_evidence = MetricEvidence(
            metric="sales_amount",
            formula="SUM(recorded_sales_amount) WHERE is_formal_sales_status=true",
            business_dates=(date(2026, 1, 14), date(2026, 1, 15)),
            data_version_id="00000000-0000-4000-8000-000000000010",
            data_version_key="public-synthetic-v1",
            source_system="public-synthetic",
            status_filter="is_formal_sales_status=true",
        )
        result = AssistantResult(
            answer="公开合成指标答案",
            sources=[],
            decision=RouteDecision(
                Intent.STRUCTURED_METRIC,
                0.9,
                "受控结构化指标",
                "STRUCTURED_DATA_REQUIRED",
            ),
            session_id="api-metric",
            resolved_question="比较 2026-01-14 与 2026-01-15 的销售额",
            answer_mode="controlled_metric",
            metric_evidence=metric_evidence,
        )
        with patch("app.main.assistant.handle", return_value=result):
            response = chat(
                ChatRequest(
                    session_id="api-metric", question="比较 2026-01-14 与 2026-01-15 的销售额"
                )
            )

        self.assertIsNotNone(response.metric_evidence)
        self.assertEqual(response.metric_evidence.formula, metric_evidence.formula)
        self.assertEqual(
            response.metric_evidence.business_dates, list(metric_evidence.business_dates)
        )
        self.assertEqual(response.metric_evidence.data_version_key, "public-synthetic-v1")

    def test_chat_returns_rag_source_scores_and_knowledge_base_version(self) -> None:
        rag_evidence = RagEvidence(
            knowledge_base_version_id="kb-id",
            knowledge_base_version_key="kb-public-synthetic-v1",
            retrieval_contract_version="retrieval-local-v1",
            retrieval_mode="authorized_local_tfidf",
        )
        result = AssistantResult(
            answer="公开合成授权资料答案",
            sources=[
                SearchResult(
                    text="七天内可以申请退货。",
                    score=0.85,
                    position=1,
                    source="public-policy.txt",
                    document_version_id="doc-id",
                )
            ],
            decision=RouteDecision(
                Intent.RAG_DOCUMENT,
                0.9,
                "授权文档检索",
                "AUTHORIZED_DOCUMENT_REQUIRED",
            ),
            session_id="api-rag",
            resolved_question="七天无理由规则是什么？",
            answer_mode="authorized_rag",
            retrieval_mode="authorized_local_tfidf",
            rag_evidence=rag_evidence,
        )
        with patch("app.main.assistant.handle", return_value=result):
            response = chat(ChatRequest(session_id="api-rag", question="七天无理由规则是什么？"))

        self.assertEqual(response.sources[0].score, 0.85)
        self.assertEqual(response.sources[0].document_version_id, "doc-id")
        self.assertIsNotNone(response.rag_evidence)
        self.assertEqual(response.rag_evidence.knowledge_base_version_key, "kb-public-synthetic-v1")


if __name__ == "__main__":
    unittest.main()
