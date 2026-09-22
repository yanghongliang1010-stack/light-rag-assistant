# =============================================================================
# QA Core 模块说明：backend/tests/test_local_protocol_integration.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""阶段 9 本机协议集成测试：只使用临时库、内存队列和回环 HTTP 服务。"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import tempfile
import unittest
from contextlib import contextmanager
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit
from uuid import uuid4

from app.auth_bootstrap import AUTH_FOUNDATION_REVISION, app_user, metadata
from app.bailian import BailianClient
from app.import_models import data_version, import_batch, import_file, import_task
from app.ingestion_worker import IngestionWorker
from app.llm_provider import CompatibleAPIProvider, LLMProviderRequest
from app.settings import BailianRagSettings
from celery import Celery
from celery.contrib.testing.worker import start_worker
from kombu import Connection
from redis import Redis
from sqlalchemy import create_engine, select

SYNTHETIC_USER_ID = "00000000-0000-4000-8000-000000000001"
SYNTHETIC_NOW = datetime(2026, 8, 24, tzinfo=UTC)


class _LoopbackAdapterHandler(BaseHTTPRequestHandler):
    """受控本机协议替身，记录结构而不输出或保存业务内容。"""

    received: list[tuple[str, str, dict[str, object]]] = []

    def do_POST(self) -> None:  # noqa: N802
        raw_body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        body = json.loads(raw_body.decode("utf-8"))
        self.__class__.received.append((self.path, self.headers.get("Authorization", ""), body))
        if self.path == "/embeddings":
            response = {
                "data": [
                    {"index": index, "embedding": [float(index), 1.0]}
                    for index, _ in enumerate(body["input"])
                ]
            }
        elif self.path == "/reranks":
            response = {"results": [{"index": 0, "relevance_score": 0.99}]}
        elif self.path == "/chat/completions":
            response = {"choices": [{"message": {"content": "受控本机模型响应"}}]}
        else:
            self.send_error(404)
            return
        encoded = json.dumps(response, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, _format: str, *_args: object) -> None:
        """测试不向标准输出记录请求内容。"""


@contextmanager
def _loopback_adapter_server():
    _LoopbackAdapterHandler.received = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _LoopbackAdapterHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


class LocalProtocolIntegrationTests(unittest.TestCase):
    def test_database_and_real_celery_worker_publish_a_synthetic_import(self) -> None:
        """真实 SQLite 文件库与实际 Celery 消费线程共同完成一次导入。"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            private_root = root / "private"
            incoming = private_root / "incoming"
            incoming.mkdir(parents=True)
            engine = create_engine(f"sqlite:///{root / 'integration.sqlite3'}")
            metadata.create_all(engine)
            self._seed_database(engine)
            task_id = self._seed_pending_import(engine, incoming)
            ingestion = IngestionWorker(engine, private_root)
            celery = Celery(
                "qa_core_local_protocol_integration",
                broker="memory://",
                backend="cache+memory://",
            )
            celery.conf.update(task_always_eager=False, task_ignore_result=False)

            @celery.task(name="qa_core.local_protocol_ingest")
            def consume_import(queued_task_id: str) -> dict[str, str | None]:
                result = ingestion.run(queued_task_id, now=SYNTHETIC_NOW)
                return {"task_id": result.task_id, "state": result.state}

            with start_worker(celery, pool="solo", concurrency=1, perform_ping_check=False):
                response = consume_import.delay(task_id).get(timeout=10)

            self.assertEqual(response, {"task_id": task_id, "state": "completed"})
            with engine.connect() as connection:
                task_state = connection.execute(
                    select(import_task.c.state).where(import_task.c.task_id == task_id)
                ).scalar_one()
                published = connection.execute(select(data_version.c.visibility_state)).scalar_one()
            self.assertEqual(task_state, "completed")
            self.assertEqual(published, "published")

    def test_rag_and_llm_provider_exchange_json_with_a_loopback_server(self) -> None:
        """验证受控适配器实际走 HTTP、认证头和 JSON 协议，不连接第三方。"""
        with _loopback_adapter_server() as base_url:
            rag_client = BailianClient(
                BailianRagSettings(
                    api_key="loopback-rag-token",
                    embedding_url=f"{base_url}/embeddings",
                    rerank_url=f"{base_url}/reranks",
                    embedding_dimensions=2,
                    max_retries=0,
                )
            )
            vectors = rag_client.embed_texts(["公开合成资料", "公开合成问题"])
            ranked = rag_client.rerank("公开合成问题", ["公开合成资料"], top_n=1)
            model = CompatibleAPIProvider(
                {
                    "LLM_BASE_URL": f"{base_url}/chat/completions",
                    "LLM_API_KEY": "loopback-model-token",
                    "LLM_MODEL": "local-test",
                    "MODEL_RUNTIME_MODE": "LOCAL_MODEL_APPROVED",
                    "LLM_TIMEOUT_SECONDS": 2.0,
                    "LLM_MAX_RETRIES": 0,
                }
            ).chat(
                LLMProviderRequest(
                    system_instruction="公开合成系统规则",
                    user_message="公开合成问题",
                )
            )

        self.assertEqual(vectors, [[0.0, 1.0], [1.0, 1.0]])
        self.assertEqual(ranked, [(0, 0.99)])
        self.assertEqual(model.text, "受控本机模型响应")
        received = _LoopbackAdapterHandler.received
        self.assertEqual(
            [item[0] for item in received], ["/embeddings", "/reranks", "/chat/completions"]
        )
        self.assertEqual(received[0][1], "Bearer loopback-rag-token")
        self.assertEqual(received[2][1], "Bearer loopback-model-token")
        self.assertEqual(received[0][2]["input"], ["公开合成资料", "公开合成问题"])
        self.assertEqual(received[1][2]["top_n"], 1)

    @staticmethod
    def _seed_database(engine) -> None:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO alembic_version (version_num) VALUES (?)",
                (AUTH_FOUNDATION_REVISION,),
            )
            connection.execute(
                app_user.insert().values(
                    user_id=SYNTHETIC_USER_ID,
                    login_name="synthetic.owner",
                    password_hash="synthetic-hash",
                    account_state="active",
                    failed_login_count=0,
                    locked_until=None,
                    created_at=SYNTHETIC_NOW,
                    disabled_at=None,
                )
            )

    @staticmethod
    def _seed_pending_import(engine, incoming: Path) -> str:
        product_path = incoming / "products.csv"
        order_path = incoming / "orders.csv"
        LocalProtocolIntegrationTests._write_csv(
            product_path,
            [
                "product_id",
                "product_name",
                "category_name",
                "listed_price",
                "product_status",
                "department_name",
            ],
            [["SYN-P001", "合成马克杯", "合成家居", "60.00", "在售", "合成部门"]],
        )
        LocalProtocolIntegrationTests._write_csv(
            order_path,
            [
                "order_detail_id",
                "order_id",
                "ordered_at",
                "product_id",
                "item_quantity",
                "original_unit_price",
                "gross_sales_amount",
                "discount_amount",
                "recorded_sales_amount",
                "recorded_profit_amount",
                "order_status",
            ],
            [
                [
                    "SYN-L001",
                    "SYN-O001",
                    "2026-01-14T10:00:00+08:00",
                    "SYN-P001",
                    "1",
                    "60.00",
                    "60.00",
                    "0.00",
                    "60.00",
                    "25.00",
                    "已完成",
                ]
            ],
        )
        batch_id, task_id = str(uuid4()), str(uuid4())
        with engine.begin() as connection:
            connection.execute(
                import_batch.insert().values(
                    batch_id=batch_id,
                    submitted_by_user_id=SYNTHETIC_USER_ID,
                    batch_type="HISTORICAL_FULL",
                    source_system="public-synthetic",
                    source_export_id=f"integration-{task_id}",
                    schema_version="qa-core-public-example-v1",
                    idempotency_key=hashlib.sha256(task_id.encode("utf-8")).hexdigest(),
                    source_exported_at=None,
                    received_at=SYNTHETIC_NOW,
                    time_basis="SYNTHETIC",
                    timezone="Asia/Shanghai",
                    currency="CNY",
                    session_mode="NO_SESSION",
                    business_date_start=None,
                    business_date_end=None,
                    complete_snapshot=True,
                    previous_cursor=None,
                    current_cursor=None,
                    authorization_scope_ref="public-test-only",
                    created_at=SYNTHETIC_NOW,
                    updated_at=SYNTHETIC_NOW,
                )
            )
            connection.execute(
                import_file.insert(),
                [
                    LocalProtocolIntegrationTests._file_values(
                        batch_id, "PRODUCT_MASTER", product_path
                    ),
                    LocalProtocolIntegrationTests._file_values(
                        batch_id, "ORDER_DETAIL", order_path
                    ),
                ],
            )
            connection.execute(
                import_task.insert().values(
                    task_id=task_id,
                    correlation_id="00000000-0000-4000-8000-000000000804",
                    batch_id=batch_id,
                    attempt_no=1,
                    recovered_from_task_id=None,
                    manifest_fingerprint="a" * 64,
                    task_type="INGEST_AND_PUBLISH",
                    state="pending",
                    created_at=SYNTHETIC_NOW,
                    state_changed_at=SYNTHETIC_NOW,
                    claimed_at=None,
                    finished_at=None,
                    failed_from_state=None,
                    failure_code=None,
                    created_by_user_id=SYNTHETIC_USER_ID,
                )
            )
        return task_id

    @staticmethod
    def _file_values(batch_id: str, entity_kind: str, path: Path) -> dict[str, object]:
        return {
            "import_file_id": str(uuid4()),
            "batch_id": batch_id,
            "entity_kind": entity_kind,
            "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "storage_key": f"incoming/{path.name}",
            "storage_state": "incoming",
            "quarantined_at": None,
            "byte_size": path.stat().st_size,
            "created_at": SYNTHETIC_NOW,
        }

    @staticmethod
    def _write_csv(path: Path, headers: list[str], rows: list[list[str]]) -> None:
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(headers)
            writer.writerows(rows)


class OptionalLocalRedisIntegrationTests(unittest.TestCase):
    """仅在负责人显式给出独立、本机 Redis 地址后连接真实 Redis。"""

    @unittest.skipUnless(
        os.getenv("QA_CORE_INTEGRATION_REDIS_URL"),
        "未设置 QA_CORE_INTEGRATION_REDIS_URL，跳过真实 Redis 集成门禁。",
    )
    def test_real_redis_and_celery_transport_are_reachable(self) -> None:
        redis_url = os.environ["QA_CORE_INTEGRATION_REDIS_URL"]
        hostname = (urlsplit(redis_url).hostname or "").lower()
        self.assertIn(hostname, {"127.0.0.1", "localhost", "::1"})
        client = Redis.from_url(redis_url, socket_connect_timeout=3, socket_timeout=5)
        self.assertTrue(client.ping())
        with Connection(redis_url, connect_timeout=3) as connection:
            connection.ensure_connection(max_retries=0)


if __name__ == "__main__":
    unittest.main()
