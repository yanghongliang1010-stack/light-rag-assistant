# =============================================================================
# QA Core 模块说明：backend/tests/test_observability.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import asyncio
import inspect
import json
import logging
import os
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

import httpx
from fastapi import Request

os.environ["RAG_PROVIDER"] = "local"

from app.auth_service import AuthenticationError
from app.main import _api_endpoint_group, app, health_live, unexpected_error
from app.observability import (
    ApiRequestMetrics,
    JsonEventFormatter,
    _remove_file_handlers,
    api_request_metrics,
    configure_private_file_logging,
    configure_private_file_logging_from_environment,
    correlation_context,
    log_event,
)


class ObservabilityTests(unittest.TestCase):
    def tearDown(self) -> None:
        _remove_file_handlers()

    def get_asgi(self, path: str, *, headers: dict[str, str] | None = None) -> httpx.Response:
        async def send_request() -> httpx.Response:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                return await client.get(path, headers=headers)

        return asyncio.run(send_request())

    def post_asgi(self, path: str, *, json_body: dict[str, str]) -> httpx.Response:
        async def send_request() -> httpx.Response:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                return await client.post(path, json=json_body)

        return asyncio.run(send_request())

    def test_health_response_contains_generated_request_id(self) -> None:
        response = self.get_asgi("/api/v1/health/live")
        self.assertEqual(response.status_code, 200)
        UUID(response.headers["X-Request-ID"])
        UUID(response.headers["X-Correlation-ID"])
        self.assertNotEqual(response.headers["X-Request-ID"], response.headers["X-Correlation-ID"])

    def test_liveness_handler_remains_async_and_dependency_free(self) -> None:
        self.assertTrue(inspect.iscoroutinefunction(health_live))
        response = asyncio.run(health_live())
        self.assertEqual(response.status, "ok")

    def test_request_id_is_generated_by_server_not_copied_from_request(self) -> None:
        response = self.get_asgi("/api/v1/health/live", headers={"X-Request-ID": "client-provided"})
        self.assertNotEqual(response.headers["X-Request-ID"], "client-provided")

    def test_missing_route_returns_safe_message_and_matching_request_id(self) -> None:
        response = self.get_asgi("/api/v1/not-found")
        self.assertEqual(response.status_code, 404)
        body = response.json()
        self.assertEqual(body["detail"], "请求的页面或接口不存在。")
        self.assertEqual(body["request_id"], response.headers["X-Request-ID"])

    def test_validation_error_hides_raw_request_details(self) -> None:
        async def send_request() -> httpx.Response:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                return await client.post("/api/v1/chat", json={"question": ""})

        with patch("app.main.auth_service", None):
            response = asyncio.run(send_request())
        self.assertEqual(response.status_code, 422)
        body = response.json()
        self.assertEqual(body["detail"], "请求参数不符合要求，请检查后重试。")
        self.assertEqual(body["request_id"], response.headers["X-Request-ID"])
        self.assertNotIn("min_length", response.text)

    def test_unexpected_error_hides_exception_detail_and_has_request_id(self) -> None:
        request = Request({"type": "http", "method": "GET", "headers": []})
        response = asyncio.run(unexpected_error(request, RuntimeError("private stack detail")))
        body = json.loads(response.body)
        self.assertEqual(response.status_code, 500)
        self.assertEqual(body["detail"], "服务暂时无法完成请求，请稍后重试。")
        self.assertNotIn("private stack detail", response.body.decode())
        self.assertEqual(body["request_id"], response.headers["X-Request-ID"])

    def test_configured_auth_rejects_anonymous_business_query(self) -> None:
        class AuthRequiredService:
            def authenticated_user(self, _: str) -> str:
                raise AuthenticationError("AUTH_REQUIRED")

        with patch("app.main.auth_service", AuthRequiredService()):
            response = self.get_asgi("/api/v1/products")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "需要登录。")
        self.assertEqual(response.json()["request_id"], response.headers["X-Request-ID"])

    def test_configured_auth_rejects_anonymous_agent_control_plane_access(self) -> None:
        class AuthRequiredService:
            def authenticated_user(self, _: str) -> str:
                raise AuthenticationError("AUTH_REQUIRED")

        with patch("app.main.auth_service", AuthRequiredService()):
            for path in (
                "/api/v1/agents/platform",
                "/api/v1/agents",
                "/api/v1/workflows",
            ):
                with self.subTest(path=path):
                    response = self.get_asgi(path)
                    self.assertEqual(response.status_code, 401)
                    self.assertEqual(response.json()["detail"], "需要登录。")

            response = self.post_asgi(
                "/api/v1/agent-plans/preview",
                json_body={"question": "查询 2026-09-01 的销售额"},
            )
            self.assertEqual(response.status_code, 401)

    def test_configured_auth_defaults_all_business_apis_to_protected(self) -> None:
        class AuthRequiredService:
            def authenticated_user(self, _: str) -> str:
                raise AuthenticationError("AUTH_REQUIRED")

        with patch("app.main.auth_service", AuthRequiredService()):
            for path in (
                "/api/v1/system/status",
                "/api/v1/system/metrics/api",
                "/api/v1/knowledge-bases/duplicates",
                "/api/v1/admin/observability/improvements",
            ):
                with self.subTest(path=path):
                    response = self.get_asgi(path)
                    self.assertEqual(response.status_code, 401)

            self.assertEqual(self.get_asgi("/api/v1/health/live").status_code, 200)

    def test_agent_control_plane_http_contract_is_read_only_and_does_not_echo_question(
        self,
    ) -> None:
        marker = "PRIVATE-PLAN-MARKER"
        with patch("app.main.auth_service", None):
            platform = self.get_asgi("/api/v1/agents/platform")
            agents = self.get_asgi("/api/v1/agents")
            workflows = self.get_asgi("/api/v1/workflows")
            preview = self.post_asgi(
                "/api/v1/agent-plans/preview",
                json_body={"question": f"查询 2026-09-01 的销售额 {marker}"},
            )

        self.assertEqual(platform.status_code, 200)
        self.assertEqual(platform.json()["workflow_execution_state"], "disabled")
        self.assertEqual(platform.json()["active_runtime"], "qa_core")
        self.assertEqual(len(agents.json()), 13)
        self.assertEqual(len(workflows.json()), 9)
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.json()["execution_mode"], "fixed_graph_preview")
        self.assertNotIn(marker, preview.text)

    def test_structured_log_only_contains_whitelisted_metadata(self) -> None:
        stream = StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(JsonEventFormatter())
        logger = logging.getLogger("qa_core.test")
        logger.handlers = [handler]
        logger.propagate = False
        logger.setLevel(logging.INFO)
        logger.info(
            "request.completed",
            extra={
                "event_name": "request.completed",
                "component": "api",
                "metadata": {"request_id": "safe-id", "question": "不应记录", "answer": "不应记录"},
            },
        )
        payload = json.loads(stream.getvalue())
        self.assertEqual(payload["request_id"], "safe-id")
        self.assertNotIn("question", payload)
        self.assertNotIn("answer", payload)

    def test_log_event_discards_non_whitelisted_fields(self) -> None:
        with patch("app.observability.get_logger") as logger:
            log_event(
                "request.completed",
                component="api",
                request_id="safe-id",
                question="不应记录",
                answer="不应记录",
            )
        metadata = logger.return_value.info.call_args.kwargs["extra"]["metadata"]
        self.assertEqual(metadata, {"request_id": "safe-id"})

    def test_log_event_inherits_the_bound_correlation_id(self) -> None:
        correlation_id = "00000000-0000-4000-8000-000000000801"
        with patch("app.observability.get_logger") as logger:
            with correlation_context(correlation_id):
                log_event("query.retrieved", component="rag", question="不应记录")
        metadata = logger.return_value.info.call_args.kwargs["extra"]["metadata"]
        self.assertEqual(metadata, {"correlation_id": correlation_id})

    def test_private_file_log_rotates_and_excludes_business_content(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            log_path = configure_private_file_logging(
                Path(temporary_directory), max_bytes=1, backup_count=2
            )
            file_handler = next(
                handler
                for handler in logging.getLogger("qa_core").handlers
                if getattr(handler, "_qa_core_file_handler", False)
            )
            for index in range(12):
                record = logging.LogRecord(
                    "qa_core",
                    logging.INFO,
                    __file__,
                    0,
                    "api.completed",
                    (),
                    None,
                )
                record.event_name = "api.completed"
                record.component = "api"
                record.metadata = {
                    "request_id": f"safe-{index}",
                    "question": "不可写入的问题原文",
                    "answer": "不可写入的答案原文",
                    "session_secret": "不可写入的密钥",
                }
                file_handler.handle(record)
            file_handler.flush()

            log_files = sorted(Path(temporary_directory).glob("qa-core.jsonl*"))
            self.assertGreaterEqual(len(log_files), 2)
            self.assertLessEqual(len(log_files), 3)
            combined = "".join(log_file.read_text(encoding="utf-8") for log_file in log_files)
            self.assertNotIn("不可写入的问题原文", combined)
            self.assertNotIn("不可写入的答案原文", combined)
            self.assertNotIn("不可写入的密钥", combined)
            self.assertIn('"event_name":"api.completed"', combined)
            self.assertEqual(log_path.name, "qa-core.jsonl")

    def test_environment_file_logging_rejects_log_root_outside_private_root(self) -> None:
        with (
            tempfile.TemporaryDirectory() as private_directory,
            tempfile.TemporaryDirectory() as log_directory,
        ):
            with patch.dict(
                os.environ,
                {
                    "QA_CORE_ENV": "pilot",
                    "QA_CORE_TESTING": "false",
                    "QA_CORE_LOGGING_ENABLED": "true",
                    "QA_CORE_PRIVATE_ROOT": private_directory,
                    "QA_CORE_LOG_ROOT": log_directory,
                },
                clear=False,
            ):
                with self.assertRaisesRegex(RuntimeError, "LOG_ROOT_OUTSIDE_PRIVATE_ROOT"):
                    configure_private_file_logging_from_environment()

    def test_api_metrics_aggregate_only_fixed_labels_error_rates_and_latency_histogram(
        self,
    ) -> None:
        metrics = ApiRequestMetrics()
        metrics.record(endpoint_group="health", status_code=200, latency_ms=4)
        metrics.record(endpoint_group="chat", status_code=404, latency_ms=60)
        metrics.record(endpoint_group="chat", status_code=500, latency_ms=800)

        snapshot = metrics.snapshot()

        self.assertEqual(snapshot["total_requests"], 3)
        self.assertEqual(snapshot["client_error_requests"], 1)
        self.assertEqual(snapshot["server_error_requests"], 1)
        self.assertEqual(snapshot["client_error_rate"], round(1 / 3, 4))
        self.assertEqual(snapshot["server_error_rate"], round(1 / 3, 4))
        self.assertEqual(snapshot["latency"]["p50_upper_bound_ms"], 100)  # type: ignore[index]
        self.assertEqual(snapshot["latency"]["p95_upper_bound_ms"], 1_000)  # type: ignore[index]
        self.assertEqual(
            snapshot["request_series"],
            [
                {
                    "endpoint_group": "chat",
                    "http_status_class": "4xx",
                    "outcome": "client_error",
                    "request_count": 1,
                },
                {
                    "endpoint_group": "chat",
                    "http_status_class": "5xx",
                    "outcome": "server_error",
                    "request_count": 1,
                },
                {
                    "endpoint_group": "health",
                    "http_status_class": "2xx",
                    "outcome": "success",
                    "request_count": 1,
                },
            ],
        )

    def test_api_metrics_reject_uncontrolled_endpoint_group(self) -> None:
        with self.assertRaisesRegex(ValueError, "API_METRIC_ENDPOINT_GROUP_NOT_ALLOWED"):
            ApiRequestMetrics().record(
                endpoint_group="/orders/private-123", status_code=200, latency_ms=1
            )

    def test_knowledge_base_endpoint_uses_an_allowed_metric_group(self) -> None:
        self.assertEqual(_api_endpoint_group("/api/v1/knowledge-bases"), "knowledge")
        metrics = ApiRequestMetrics()
        metrics.record(endpoint_group="knowledge", status_code=201, latency_ms=1)
        self.assertEqual(metrics.snapshot()["request_series"][0]["endpoint_group"], "knowledge")  # type: ignore[index]

    def test_agent_control_plane_uses_an_allowed_metric_group(self) -> None:
        self.assertEqual(_api_endpoint_group("/api/v1/agents"), "agents")
        self.assertEqual(_api_endpoint_group("/api/v1/workflows"), "agents")
        self.assertEqual(_api_endpoint_group("/api/v1/agent-plans/preview"), "agents")
        metrics = ApiRequestMetrics()
        metrics.record(endpoint_group="agents", status_code=200, latency_ms=1)
        self.assertEqual(metrics.snapshot()["request_series"][0]["endpoint_group"], "agents")  # type: ignore[index]

    def test_api_metrics_endpoint_returns_a_safe_snapshot(self) -> None:
        response = self.get_asgi("/api/v1/system/metrics/api")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("total_requests", payload)
        self.assertIn("latency", payload)
        self.assertIn("request_series", payload)
        self.assertNotIn("request_id", response.text)
        self.assertNotIn("correlation_id", response.text)

    def test_api_metrics_exclude_page_requests_and_count_api_requests(self) -> None:
        api_request_metrics.reset()
        self.get_asgi("/")
        self.get_asgi("/api/v1/health/live")

        snapshot = api_request_metrics.snapshot()

        self.assertEqual(snapshot["total_requests"], 1)
        self.assertEqual(snapshot["request_series"][0]["endpoint_group"], "health")  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()
