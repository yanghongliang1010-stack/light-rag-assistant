"""637 个独立 SQL 金标准问题及同题真实认证 FastAPI 链路验证。"""

from __future__ import annotations

import tempfile
import time
import unittest
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from unittest.mock import patch

import app.main as main_module
from app.agent_runtime import FallbackRuntimeAdapter
from app.auth_service import AuthenticationService
from app.commerce import CommerceStore
from app.document_store import DocumentStore
from app.import_models import data_version, order_detail_fact
from app.knowledge_store import DatabaseAuthorizedRagService
from app.memory import ConversationMemory
from app.mixed_analysis import MixedAnalysisService
from app.query_response_cache import QueryResponseCache
from app.service import EcommerceAssistant
from app.structured_metrics import MetricName, StructuredMetricError
from evaluation.database_cases import DatabaseCase, PublicDatabaseFixture
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from tests.factories import write_commerce_fixture

MEASUREMENTS: dict[str, list[dict[str, object]]] = {"database": [], "fastapi": []}


class DatabaseChainQualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory(prefix="qa-core-chain-public-")
        cls.fixture = PublicDatabaseFixture(Path(cls.directory.name))
        cls.cases = {case.case_id: case for case in cls.fixture.cases()}
        cls.memory = ConversationMemory()
        root = write_commerce_fixture(Path(cls.directory.name) / "commerce")
        cls.rag = DatabaseAuthorizedRagService(cls.fixture.engine)
        cls.assistant = EcommerceAssistant(
            DocumentStore(root / "documents"),
            CommerceStore(root),
            cls.memory,
            structured_metrics=cls.fixture.services["retail"],
            authorized_rag=cls.rag,
            finance_metrics=cls.fixture.services["finance"],
            crm_metrics=cls.fixture.services["crm"],
            mixed_analysis=MixedAnalysisService(cls.fixture.services["retail"], cls.rag),
        )
        cls.patches = [
            patch.object(main_module, "agent_runtime", FallbackRuntimeAdapter(cls.assistant)),
            patch.object(main_module, "assistant", cls.assistant),
            patch.object(main_module, "conversation_memory", cls.memory),
            patch.object(main_module, "structured_metrics", cls.fixture.services["retail"]),
            patch.object(main_module, "query_response_cache", QueryResponseCache(enabled=False)),
            patch.object(main_module, "auth_service", AuthenticationService(cls.fixture.engine)),
        ]
        for item in cls.patches:
            item.start()
        cls.client = TestClient(main_module.app)
        response = cls.client.post(
            "/api/v1/auth/login",
            json={
                "login_name": "chain.synthetic",
                "password": "Public-Chain-Only-2026!",
            },
        )
        if response.status_code != 200:
            raise AssertionError(f"公开合成认证失败：HTTP {response.status_code}")
        cls.headers = {"X-CSRF-Token": cls.client.cookies.get("qa_core_csrf", "")}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.client.close()
        for item in reversed(cls.patches):
            item.stop()
        cls.fixture.close()
        cls.directory.cleanup()

    def _sql_case(self, case: DatabaseCase) -> None:
        started = time.perf_counter()
        result = self.fixture.services[case.domain].execute_question(case.question)
        self.assertEqual(result.plan.metric, case.metric)
        self.assertEqual(result.plan.business_dates, case.dates)
        self.assertEqual(result.values_by_date, case.expected)
        self.assertEqual(result.evidence.source_system, f"public-chain-{case.domain}")
        self.assertEqual(result.data_version_id, self.fixture.version_ids[case.domain])
        self.assertEqual(result.currency, "CNY")
        MEASUREMENTS["database"].append(
            {
                "case_id": case.case_id,
                "domain": case.domain,
                "passed": True,
                "latency_ms": (time.perf_counter() - started) * 1000,
            }
        )

    def _api_case(self, case: DatabaseCase) -> None:
        started = time.perf_counter()
        response = self.client.post(
            "/api/v1/chat",
            json={
                "question": case.question,
                "session_id": "public-quality-" + case.case_id[-35:],
            },
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        evidence = payload["metric_evidence"]
        self.assertIsNotNone(evidence, payload)
        self.assertEqual(evidence["metric"], case.metric.value)
        self.assertEqual(evidence["business_dates"], [str(day) for day in case.dates])
        self.assertEqual(evidence["data_version_id"], self.fixture.version_ids[case.domain])
        self.assertEqual(evidence["source_system"], f"public-chain-{case.domain}")
        self.assertEqual(evidence["currency"], "CNY")
        self.assertIn(self.fixture.versions[case.domain], payload["answer"])
        # 用独立账本金标准生成待核数字；不调用业务 render 函数生成期望全文。
        for day, expected in case.expected:
            if expected is None:
                printed = "不可计算（销售额为 0）"
            elif case.metric == MetricName.RECORDED_PROFIT_RATE:
                printed = f"{(expected * 100).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}%"
            elif case.metric in {MetricName.SALES_QUANTITY, MetricName.LEAD_COUNT}:
                printed = str(int(expected))
            else:
                printed = str(expected.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
            self.assertIn(f"{day} {printed}", payload["answer"])
        self.assertNotIn("987654.32", payload["answer"])
        self.assertIn("X-Request-ID", response.headers)
        MEASUREMENTS["fastapi"].append(
            {
                "case_id": case.case_id,
                "domain": case.domain,
                "passed": True,
                "latency_ms": (time.perf_counter() - started) * 1000,
            }
        )

    def test_unauthenticated_and_csrf_rejected(self) -> None:
        with TestClient(main_module.app) as anonymous:
            response = anonymous.post("/api/v1/chat", json={"question": "查询2026-01-01的销售额"})
            self.assertEqual(response.status_code, 401)
        response = self.client.post("/api/v1/chat", json={"question": "查询2026-01-01的销售额"})
        self.assertEqual(response.status_code, 403)

    def test_invalid_http_inputs_cannot_query_or_write_database(self) -> None:
        with self.fixture.engine.connect() as connection:
            before = connection.scalar(select(func.count()).select_from(order_detail_fact))
        inputs = [
            {},
            {"question": ""},
            {"question": "q" * 1001},
            {"question": 123},
            {"question": "销量", "session_id": "s" * 81},
        ]
        for payload in inputs:
            with self.subTest(payload=payload):
                response = self.client.post("/api/v1/chat", json=payload, headers=self.headers)
                self.assertEqual(response.status_code, 422)
        response = self.client.post(
            "/api/v1/chat",
            json={
                "question": "查询2026-01-01的销售额; DROP TABLE order_detail_fact",
            },
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer_mode"], "evidence_unavailable")
        with self.fixture.engine.connect() as connection:
            after = connection.scalar(select(func.count()).select_from(order_detail_fact))
        self.assertEqual(before, after)

    def test_missing_coverage_cross_domain_and_invalid_dates_are_rejected(self) -> None:
        for question in (
            "查询2025-12-31的销售额",
            "查询2026-02-01的销售额",
            "查询2026-02-30的销售额",
            "查询2026-01-01的退款率",
            "查询2026-01-01的销售额和报销金额",
        ):
            with self.subTest(question=question), self.assertRaises(StructuredMetricError):
                self.fixture.services["retail"].execute_question(question)
        with self.assertRaisesRegex(StructuredMetricError, "METRIC_NOT_ALLOWLISTED"):
            self.fixture.services["finance"].execute_question("查询2026-01-01的销售额")

    def test_published_document_rag_and_mixed_fallback_return_actual_versions(self) -> None:
        cases = [
            ("发货规则是什么", "authorized_rag"),
            ("分析2026-01-01与2026-01-02的销售额并参考运营SOP", "mixed_evidence_only"),
        ]
        for question, mode in cases:
            with self.subTest(question=question):
                response = self.client.post(
                    "/api/v1/chat", json={"question": question}, headers=self.headers
                )
                self.assertEqual(response.status_code, 200)
                payload = response.json()
                self.assertEqual(payload["answer_mode"], mode)
                self.assertEqual(
                    payload["rag_evidence"]["knowledge_base_version_id"],
                    self.fixture.publication.knowledge_base_version_id,
                )
                self.assertTrue(payload["sources"])
                if mode == "mixed_evidence_only":
                    self.assertIsNotNone(payload["metric_evidence"])
                    self.assertEqual(payload["degraded_reason"], "MODEL_NOT_CONFIGURED")

    def test_streaming_final_matches_json_contract(self) -> None:
        response = self.client.post(
            "/api/v1/chat/stream",
            json={
                "question": "查询2026-01-01的销售额",
                "session_id": "public-stream",
                "client_turn_id": "00000000-0000-4000-8000-000000000010",
            },
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/event-stream", response.headers["content-type"])
        self.assertIn(self.fixture.version_ids["retail"], response.text)
        self.assertIn("event: complete", response.text)
        self.assertNotIn("event: error", response.text)

    def test_finance_publication_version_invalidates_cached_answer(self) -> None:
        version_id = self.fixture.version_ids["finance"]
        original = self.fixture.versions["finance"]
        with patch.object(main_module, "query_response_cache", QueryResponseCache(enabled=True)):

            def ask():
                return self.client.post(
                    "/api/v1/chat",
                    json={
                        "question": "查询2026-01-01的报销金额",
                        "session_id": "public-cache-version",
                    },
                    headers=self.headers,
                ).json()

            first, second = ask(), ask()
            self.assertEqual(first["cache_status"], "miss")
            self.assertEqual(second["cache_status"], "hit")
            try:
                with self.fixture.engine.begin() as connection:
                    connection.execute(
                        data_version.update()
                        .where(data_version.c.data_version_id == version_id)
                        .values(version_key="public-chain-finance-next")
                    )
                third = ask()
                self.assertEqual(third["cache_status"], "miss")
                self.assertEqual(
                    third["metric_evidence"]["data_version_key"], "public-chain-finance-next"
                )
            finally:
                with self.fixture.engine.begin() as connection:
                    connection.execute(
                        data_version.update()
                        .where(data_version.c.data_version_id == version_id)
                        .values(version_key=original)
                    )


def _install_cases() -> None:
    # 只取生成器的确定性问题结构；类初始化时才建临时数据库。
    from evaluation.database_cases import DOMAIN, LABELS

    for metric, label in LABELS.items():
        for group, indexes in (
            ("day", range(1, 32)),
            ("compare", range(1, 31)),
            ("trend", range(2, 32)),
        ):
            for index in indexes:
                case_id = f"db-{metric.value}-{group}-{index:02}"
                for stage in ("sql", "api"):

                    def run(self, case_id=case_id, stage=stage):
                        case = self.cases[case_id]
                        return self._sql_case(case) if stage == "sql" else self._api_case(case)

                    run.__doc__ = f"{stage}: {DOMAIN[metric]} {label} {group} {index}"
                    setattr(
                        DatabaseChainQualityTests,
                        f"test_{stage}_{metric.value}_{group}_{index:02}",
                        run,
                    )


_install_cases()

if __name__ == "__main__":
    unittest.main()
