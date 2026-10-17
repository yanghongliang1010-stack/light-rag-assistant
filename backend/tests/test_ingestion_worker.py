# =============================================================================
# QA Core 模块说明：backend/tests/test_ingestion_worker.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import csv
import hashlib
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from app import (
    execution_records,  # noqa: F401 - register shared execution FK before metadata.create_all
)
from app.alerting import ALERT_RULE_IMPORT_FAILED, ImportAlertEvaluator
from app.auth_bootstrap import AUTH_FOUNDATION_REVISION, app_user, metadata
from app.import_metrics import ImportMetricsService
from app.import_models import (
    data_version,
    import_batch,
    import_failure_report,
    import_file,
    import_task,
    import_task_checkpoint,
    order_detail_fact,
    product_snapshot,
)
from app.import_publication import ImportPublicationService, PublicationError
from app.ingestion_worker import (
    DATACO_ORDER_HEADERS,
    DATACO_PRODUCT_HEADERS,
    FORBIDDEN_FIELD_NAMES,
    PRODUCT_HEADERS,
    IngestionError,
    IngestionWorker,
    TransientIngestionError,
    WorkerResult,
)
from app.query_versions import resolve_current_published_data_version
from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError

SYNTHETIC_USER_ID = "00000000-0000-4000-8000-000000000001"
SYNTHETIC_SCHEMA = "qa-core-public-example-v1"


class RecordingCacheCleaner:
    def __init__(self, engine) -> None:
        self.engine = engine
        self.calls: list[tuple[str, str | None, str]] = []

    def clear_after_data_publication(
        self,
        *,
        source_system: str,
        retired_data_version_id: str | None,
        published_data_version_id: str,
    ) -> None:
        current = resolve_current_published_data_version(self.engine, source_system=source_system)
        if current is None or current["data_version_id"] != published_data_version_id:
            raise AssertionError("缓存清理不得早于版本发布事务提交")
        self.calls.append((source_system, retired_data_version_id, published_data_version_id))


class FailingCacheCleaner:
    def clear_after_data_publication(self, **_: object) -> None:
        raise RuntimeError("synthetic cache unavailable")


class IngestionWorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.private_root = Path(self.temp_dir.name) / "private"
        self.incoming = self.private_root / "incoming"
        self.incoming.mkdir(parents=True)
        self.engine = create_engine(f"sqlite:///{Path(self.temp_dir.name) / 'worker.sqlite3'}")
        metadata.create_all(self.engine)
        self.now = datetime(2026, 8, 24, tzinfo=UTC)
        with self.engine.begin() as connection:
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
                    created_at=self.now,
                    disabled_at=None,
                )
            )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_worker_publishes_validated_facts_and_completes_task(self) -> None:
        task_id = self._create_pending_task()

        result = IngestionWorker(self.engine, self.private_root).run(task_id, now=self.now)

        self.assertEqual(result.state, "completed")
        self.assertEqual(result.index_result, "not_applicable_no_authorized_documents")
        self.assertEqual(result.cache_cleanup_state, "completed")
        with self.engine.connect() as connection:
            version = connection.execute(select(data_version)).mappings().one()
            task = connection.execute(select(import_task)).mappings().one()
            checkpoints = (
                connection.execute(
                    select(import_task_checkpoint).order_by(import_task_checkpoint.c.sequence_no)
                )
                .mappings()
                .all()
            )
            self.assertEqual(len(connection.execute(select(product_snapshot)).all()), 3)
            self.assertEqual(len(connection.execute(select(order_detail_fact)).all()), 5)
        self.assertEqual(version["visibility_state"], "published")
        self.assertEqual(version["data_version_id"], result.candidate_data_version_id)
        self.assertEqual(version["version_key"], f"data-{result.candidate_data_version_id}")
        self.assertEqual(task["state"], "completed")
        self.assertEqual(task["finished_at"].replace(tzinfo=UTC), self.now)
        self.assertEqual(version["published_at"].replace(tzinfo=UTC), self.now)
        self.assertEqual(
            [(row["sequence_no"], row["checkpoint_key"]) for row in checkpoints],
            [
                (10, "MANIFEST_LOCKED"),
                (20, "INPUTS_VERIFIED"),
                (30, "SCHEMA_AND_KEYS_VALIDATED"),
                (40, "CANDIDATE_VERSION_ALLOCATED"),
                (50, "PRODUCT_SNAPSHOT_STAGED"),
                (60, "ORDER_FACTS_STAGED"),
                (70, "RECONCILIATION_PASSED"),
                (80, "INDEX_REQUIREMENT_DECIDED"),
                (90, "INDEX_VERIFIED_OR_NA"),
            ],
        )
        self.assertEqual(
            checkpoints[2]["summary_json"], {"product_count": 3, "order_detail_count": 5}
        )
        self.assertEqual(checkpoints[4]["summary_json"], {"product_count": 3})
        self.assertEqual(checkpoints[5]["summary_json"], {"order_detail_count": 5})
        self.assertFalse(checkpoints[7]["summary_json"]["index_required"])
        self.assertEqual(
            checkpoints[8]["summary_json"]["index_result"],
            "not_applicable_no_authorized_documents",
        )
        current = resolve_current_published_data_version(
            self.engine, source_system="public-synthetic"
        )
        self.assertIsNotNone(current)
        self.assertEqual(current["data_version_id"], result.candidate_data_version_id)

    def test_worker_restart_processes_a_task_left_pending_while_worker_is_stopped(self) -> None:
        task_id = self._create_pending_task()

        with self.engine.connect() as connection:
            self.assertEqual(
                connection.execute(
                    select(import_task.c.state).where(import_task.c.task_id == task_id)
                ).scalar_one(),
                "pending",
            )

        restarted_worker = IngestionWorker(self.engine, self.private_root)
        result = restarted_worker.run(task_id, now=self.now)

        self.assertEqual(result.state, "completed")
        with self.engine.connect() as connection:
            task = connection.execute(select(import_task)).mappings().one()
            self.assertEqual(len(connection.execute(select(order_detail_fact)).all()), 5)
        self.assertEqual(task["state"], "completed")
        self.assertIsNotNone(task["finished_at"])

    def test_worker_restart_replays_a_completed_task_without_second_publication(self) -> None:
        task_id = self._create_pending_task()
        first = IngestionWorker(self.engine, self.private_root).run(task_id, now=self.now)

        replay = IngestionWorker(self.engine, self.private_root).run(task_id, now=self.now)

        self.assertEqual(first.state, "completed")
        self.assertEqual(replay.state, "completed")
        self.assertIsNone(replay.candidate_data_version_id)
        self.assertEqual(replay.index_result, "not_started")
        with self.engine.connect() as connection:
            self.assertEqual(len(connection.execute(select(data_version)).all()), 1)
            self.assertEqual(len(connection.execute(select(product_snapshot)).all()), 3)
            self.assertEqual(len(connection.execute(select(order_detail_fact)).all()), 5)

    def test_failed_publication_keeps_candidate_unqueryable(self) -> None:
        task_id = self._create_pending_task()

        with patch.object(
            ImportPublicationService,
            "publish",
            side_effect=PublicationError("PUBLISH_CHECKPOINTS_INCOMPLETE"),
        ):
            result = IngestionWorker(self.engine, self.private_root).run(task_id, now=self.now)

        self.assertEqual(result.state, "failed")
        self.assertIsNone(
            resolve_current_published_data_version(self.engine, source_system="public-synthetic")
        )

    def test_failed_publication_keeps_the_existing_formal_version_current(self) -> None:
        published_version_id = self._create_current_published_version()
        task_id = self._create_pending_task()

        with patch.object(
            ImportPublicationService,
            "publish",
            side_effect=PublicationError("PUBLISH_CHECKPOINTS_INCOMPLETE"),
        ):
            IngestionWorker(self.engine, self.private_root).run(task_id, now=self.now)

        current = resolve_current_published_data_version(
            self.engine, source_system="public-synthetic"
        )
        self.assertIsNotNone(current)
        self.assertEqual(current["data_version_id"], published_version_id)

    def test_successful_publication_retires_old_version_then_clears_its_cache(self) -> None:
        old_version_id = self._create_current_published_version()
        task_id = self._create_pending_task()
        cache_cleaner = RecordingCacheCleaner(self.engine)
        publisher = ImportPublicationService(self.engine, cache_cleaner)

        result = IngestionWorker(self.engine, self.private_root, publication_service=publisher).run(
            task_id, now=self.now
        )

        self.assertEqual(result.state, "completed")
        self.assertEqual(result.cache_cleanup_state, "completed")
        self.assertEqual(
            cache_cleaner.calls,
            [("public-synthetic", old_version_id, result.candidate_data_version_id)],
        )
        with self.engine.connect() as connection:
            versions = (
                connection.execute(select(data_version).order_by(data_version.c.created_at))
                .mappings()
                .all()
            )
        old_version = next(item for item in versions if item["data_version_id"] == old_version_id)
        new_version = next(
            item for item in versions if item["data_version_id"] == result.candidate_data_version_id
        )
        self.assertEqual(old_version["retired_at"].replace(tzinfo=UTC), self.now)
        self.assertEqual(new_version["visibility_state"], "published")
        self.assertIsNone(new_version["retired_at"])

    def test_cache_cleanup_failure_does_not_rollback_published_version(self) -> None:
        task_id = self._create_pending_task()
        publisher = ImportPublicationService(self.engine, FailingCacheCleaner())

        result = IngestionWorker(self.engine, self.private_root, publication_service=publisher).run(
            task_id, now=self.now
        )

        self.assertEqual(result.state, "completed")
        self.assertEqual(result.cache_cleanup_state, "best_effort_failed")
        current = resolve_current_published_data_version(
            self.engine, source_system="public-synthetic"
        )
        self.assertIsNotNone(current)
        self.assertEqual(current["data_version_id"], result.candidate_data_version_id)

    def test_database_rejects_an_unpublished_version_with_a_publish_timestamp(self) -> None:
        task_id = self._create_pending_task()
        with self.engine.connect() as connection:
            batch_id = connection.execute(
                select(import_task.c.batch_id).where(import_task.c.task_id == task_id)
            ).scalar_one()

        with self.assertRaises(IntegrityError):
            with self.engine.begin() as connection:
                connection.execute(
                    data_version.insert().values(
                        data_version_id=str(uuid4()),
                        version_key=f"candidate-invalid-{batch_id}",
                        origin_batch_id=batch_id,
                        schema_version=SYNTHETIC_SCHEMA,
                        source_system="public-synthetic",
                        session_mode="NO_SESSION",
                        data_date_start=None,
                        data_date_end=None,
                        source_exported_at=None,
                        received_at=self.now,
                        visibility_state="candidate",
                        published_at=self.now,
                        retired_at=None,
                        rejection_reason_code=None,
                        created_at=self.now,
                    )
                )

    def test_sensitive_column_is_rejected_without_candidate_facts(self) -> None:
        task_id = self._create_pending_task(sensitive_product_header=True)

        result = IngestionWorker(self.engine, self.private_root).run(task_id, now=self.now)

        self.assertEqual(result.state, "failed")
        with self.engine.connect() as connection:
            task = connection.execute(select(import_task)).mappings().one()
            self.assertEqual(connection.execute(select(data_version)).all(), [])
            checkpoints = (
                connection.execute(
                    select(import_task_checkpoint).order_by(import_task_checkpoint.c.sequence_no)
                )
                .mappings()
                .all()
            )
            files = connection.execute(select(import_file)).mappings().all()
            report = connection.execute(select(import_failure_report)).mappings().one()
        self.assertEqual(task["failure_code"], "SENSITIVE_FIELD_REJECTED")
        self.assertEqual(task["failed_from_state"], "validating")
        self.assertEqual([row["sequence_no"] for row in checkpoints], [10, 20])
        self.assertIsNone(result.retry_task_id)
        self.assertTrue(all(file_record["storage_state"] == "quarantined" for file_record in files))
        self.assertTrue(
            all(str(file_record["storage_key"]).startswith("quarantine/") for file_record in files)
        )
        self.assertEqual(list(self.incoming.iterdir()), [])
        self.assertEqual(len(list((self.private_root / "quarantine").iterdir())), 2)
        self.assertEqual(report["error_category"], "data_privacy")
        self.assertNotIn("phone", report["user_message"])
        self.assertNotIn("incoming", report["user_message"])
        self.assertIn("删除", report["recommended_action"])
        alerts = ImportAlertEvaluator().evaluate(
            ImportMetricsService(self.engine).snapshot(now=self.now)
        )
        self.assertEqual([alert.rule for alert in alerts], [ALERT_RULE_IMPORT_FAILED])

    def test_every_forbidden_sensitive_header_is_rejected(self) -> None:
        for field_name in FORBIDDEN_FIELD_NAMES:
            with self.subTest(field_name=field_name):
                row = {field: "public-synthetic" for field in PRODUCT_HEADERS}
                row[field_name] = "not-allowed"
                with self.assertRaisesRegex(IngestionError, "SENSITIVE_FIELD_REJECTED"):
                    IngestionWorker._verify_headers([row], PRODUCT_HEADERS)

    def test_dataco_processed_schema_maps_only_allowed_operational_fields(self) -> None:
        product = {
            "商品编号": "D-SYN-P001",
            "商品名称(中文)": "合成商品",
            "商品分类": "合成分类",
            "商品售价": "12.34",
            "商品状态": "0",
            "所属部门": "合成部门",
        }
        order = {header: "synthetic" for header in DATACO_ORDER_HEADERS}
        order.update(
            {
                "订单明细ID": "D-SYN-L001",
                "订单ID": "D-SYN-O001",
                "商品编号": "D-SYN-P001",
                "下单时间": "2026-01-14 10:00",
                "购买数量": "2",
                "商品单价(原价)": "12.34",
                "销售额": "24.68",
                "明细折扣额": "0.01",
                "明细总额": "24.67",
                "订单利润": "-5.1234",
                "订单状态": "已完成",
            }
        )

        IngestionWorker._verify_headers([product], DATACO_PRODUCT_HEADERS)
        IngestionWorker._verify_headers([order], DATACO_ORDER_HEADERS)
        mapped_product = IngestionWorker._map_dataco_product(product)
        mapped_order = IngestionWorker._map_dataco_order(order)

        self.assertEqual(mapped_product["source_product_id"], "D-SYN-P001")
        self.assertEqual(mapped_product["listed_price"].as_tuple().exponent, -2)
        self.assertEqual(mapped_order["source_order_detail_id"], "D-SYN-L001")
        self.assertEqual(mapped_order["recorded_sales_amount"].as_tuple().exponent, -2)
        self.assertTrue(mapped_order["is_formal_sales_status"])
        self.assertEqual(str(mapped_order["recorded_profit_amount"]), "-5.1234")
        self.assertEqual(
            set(mapped_order),
            {
                "source_order_detail_id",
                "source_order_id",
                "source_product_id",
                "ordered_at_local",
                "business_date",
                "order_status",
                "is_formal_sales_status",
                "item_quantity",
                "original_unit_price",
                "gross_sales_amount",
                "discount_amount",
                "recorded_sales_amount",
                "recorded_profit_amount",
            },
        )

    def test_transient_storage_failure_creates_one_new_bounded_attempt(self) -> None:
        task_id = self._create_pending_task()
        worker = IngestionWorker(self.engine, self.private_root)

        with patch("app.ingestion_worker._sha256", side_effect=OSError("synthetic storage pause")):
            result = worker.run(task_id, now=self.now)

        self.assertEqual(result.state, "failed")
        self.assertIsNotNone(result.retry_task_id)
        with self.engine.connect() as connection:
            tasks = (
                connection.execute(select(import_task).order_by(import_task.c.attempt_no))
                .mappings()
                .all()
            )
            retry_checkpoint = (
                connection.execute(
                    select(import_task_checkpoint).where(
                        import_task_checkpoint.c.task_id == result.retry_task_id
                    )
                )
                .mappings()
                .one()
            )
            self.assertEqual(connection.execute(select(import_failure_report)).all(), [])
            files = connection.execute(select(import_file)).mappings().all()
        self.assertEqual(tasks[0]["failure_code"], "PRIVATE_STORAGE_TEMPORARILY_UNAVAILABLE")
        self.assertEqual(tasks[1]["state"], "pending")
        self.assertEqual(tasks[1]["attempt_no"], 2)
        self.assertEqual(tasks[1]["recovered_from_task_id"], task_id)
        self.assertEqual(tasks[1]["correlation_id"], tasks[0]["correlation_id"])
        self.assertEqual(retry_checkpoint["checkpoint_key"], "MANIFEST_LOCKED")
        self.assertTrue(all(file_record["storage_state"] == "incoming" for file_record in files))

    def test_worker_soft_time_limit_creates_a_safe_pending_recovery_attempt(self) -> None:
        task_id = self._create_pending_task()
        worker = IngestionWorker(self.engine, self.private_root)

        with patch.object(worker, "_read_csv", side_effect=SoftTimeLimitExceeded()):
            result = worker.run(task_id, now=self.now)

        self.assertEqual(result.state, "failed")
        self.assertIsNotNone(result.retry_task_id)
        with self.engine.connect() as connection:
            tasks = (
                connection.execute(select(import_task).order_by(import_task.c.attempt_no))
                .mappings()
                .all()
            )
        self.assertEqual(tasks[0]["failure_code"], "WORKER_TIME_LIMIT_EXCEEDED")
        self.assertEqual(tasks[1]["state"], "pending")
        self.assertEqual(tasks[1]["attempt_no"], 2)

    def test_duplicate_delivery_cannot_execute_while_worker_lease_is_active(self) -> None:
        task_id = self._create_pending_task()
        worker = IngestionWorker(self.engine, self.private_root)

        claimed, claim_token = worker._claim(task_id, self.now)
        duplicate = worker.run(task_id, now=self.now + timedelta(seconds=1))

        self.assertEqual(claimed["state"], "validating")
        self.assertIsNotNone(claim_token)
        self.assertEqual(duplicate.state, "validating")
        self.assertEqual(duplicate.index_result, "not_started")
        with self.engine.connect() as connection:
            self.assertEqual(len(connection.execute(select(data_version)).all()), 0)

    def test_expired_worker_lease_is_reclaimed_and_completed(self) -> None:
        task_id = self._create_pending_task()
        worker = IngestionWorker(self.engine, self.private_root)
        worker._claim(task_id, self.now)

        recovered = worker.run(task_id, now=self.now + timedelta(minutes=31))

        self.assertEqual(recovered.state, "completed")
        with self.engine.connect() as connection:
            task = (
                connection.execute(select(import_task).where(import_task.c.task_id == task_id))
                .mappings()
                .one()
            )
        self.assertEqual(task["state"], "completed")
        self.assertIsNone(task["claim_token"])
        self.assertIsNone(task["claim_expires_at"])

    def test_retry_resumes_candidate_committed_before_transient_publication_failure(self) -> None:
        task_id = self._create_pending_task()
        worker = IngestionWorker(self.engine, self.private_root)

        with patch.object(worker.publication_service, "publish", side_effect=TimeoutError()):
            first = worker.run(task_id, now=self.now)

        self.assertEqual(first.state, "failed")
        self.assertIsNotNone(first.retry_task_id)
        with self.engine.connect() as connection:
            candidate_before = connection.execute(select(data_version)).mappings().one()
        self.assertEqual(candidate_before["visibility_state"], "candidate")

        recovered = IngestionWorker(self.engine, self.private_root).run(
            str(first.retry_task_id), now=self.now + timedelta(minutes=1)
        )

        self.assertEqual(recovered.state, "completed")
        self.assertEqual(recovered.candidate_data_version_id, candidate_before["data_version_id"])
        with self.engine.connect() as connection:
            versions = connection.execute(select(data_version)).mappings().all()
        self.assertEqual(len(versions), 1)
        self.assertEqual(versions[0]["visibility_state"], "published")

    def test_transient_failures_stop_after_three_total_attempts(self) -> None:
        task_id = self._create_pending_task()
        worker = IngestionWorker(self.engine, self.private_root)

        with patch.object(
            worker,
            "_read_csv",
            side_effect=TransientIngestionError("PRIVATE_STORAGE_TEMPORARILY_UNAVAILABLE"),
        ):
            first = worker.run(task_id, now=self.now)
            second = worker.run(str(first.retry_task_id), now=self.now)
            third = worker.run(str(second.retry_task_id), now=self.now)

        self.assertIsNotNone(first.retry_task_id)
        self.assertIsNotNone(second.retry_task_id)
        self.assertIsNone(third.retry_task_id)
        with self.engine.connect() as connection:
            tasks = (
                connection.execute(select(import_task).order_by(import_task.c.attempt_no))
                .mappings()
                .all()
            )
        self.assertEqual([task["attempt_no"] for task in tasks], [1, 2, 3])
        self.assertTrue(all(task["state"] == "failed" for task in tasks))

    def test_duplicate_order_detail_is_rejected_without_silent_accumulation(self) -> None:
        task_id = self._create_pending_task(duplicate_order_detail=True)

        result = IngestionWorker(self.engine, self.private_root).run(task_id, now=self.now)

        self.assertEqual(result.state, "failed")
        with self.engine.connect() as connection:
            task = connection.execute(select(import_task)).mappings().one()
            self.assertEqual(connection.execute(select(order_detail_fact)).all(), [])
        self.assertEqual(task["failure_code"], "DUPLICATE_ORDER_DETAIL_ID")

    def test_celery_task_delegates_only_its_task_id_to_the_worker(self) -> None:
        from app.celery_worker import ingest_and_publish

        fake_worker = type(
            "Worker",
            (),
            {
                "run": lambda _, task_id: WorkerResult(
                    task_id, "indexing", "candidate-id", "not_applicable_no_authorized_documents"
                )
            },
        )()
        with patch("app.celery_worker.service_from_environment", return_value=fake_worker):
            response = ingest_and_publish.run("00000000-0000-4000-8000-000000000003")

        self.assertEqual(response["task_id"], "00000000-0000-4000-8000-000000000003")
        self.assertEqual(response["state"], "indexing")

    def test_celery_task_queues_only_the_new_retry_task_id(self) -> None:
        from app.celery_worker import celery_app, ingest_and_publish

        retry_task_id = "00000000-0000-4000-8000-000000000004"
        fake_worker = type(
            "Worker",
            (),
            {
                "run": lambda _, task_id: WorkerResult(
                    task_id, "failed", None, "not_applicable", retry_task_id=retry_task_id
                )
            },
        )()
        with (
            patch("app.celery_worker.service_from_environment", return_value=fake_worker),
            patch.object(celery_app, "send_task") as send_task,
        ):
            response = ingest_and_publish.run("00000000-0000-4000-8000-000000000003")

        self.assertEqual(response["retry_task_id"], retry_task_id)
        send_task.assert_called_once_with(
            "qa_core.ingest_and_publish",
            args=[retry_task_id],
            kwargs={},
            queue="qa_core.ingestion",
            countdown=10,
        )

    def test_celery_retry_redis_failure_does_not_erase_the_pending_retry(self) -> None:
        from app.celery_worker import celery_app, ingest_and_publish

        task_id = self._create_pending_task()
        worker = IngestionWorker(self.engine, self.private_root)
        with (
            patch("app.celery_worker.service_from_environment", return_value=worker),
            patch(
                "app.ingestion_worker._sha256",
                side_effect=OSError("synthetic storage pause"),
            ),
            patch.object(
                celery_app, "send_task", side_effect=ConnectionError("synthetic redis down")
            ) as send_task,
        ):
            response = ingest_and_publish.run(task_id)

        self.assertEqual(response["state"], "failed")
        self.assertIsNotNone(response["retry_task_id"])
        retry_task_id = str(response["retry_task_id"])
        send_task.assert_called_once_with(
            "qa_core.ingest_and_publish",
            args=[retry_task_id],
            kwargs={},
            queue="qa_core.ingestion",
            countdown=10,
        )
        with self.engine.connect() as connection:
            retry_task = (
                connection.execute(
                    select(import_task).where(import_task.c.task_id == retry_task_id)
                )
                .mappings()
                .one()
            )
        self.assertEqual(retry_task["state"], "pending")
        self.assertEqual(retry_task["attempt_no"], 2)

    def _create_pending_task(
        self, *, sensitive_product_header: bool = False, duplicate_order_detail: bool = False
    ) -> str:
        product_path = self.incoming / "synthetic-products.csv"
        order_path = self.incoming / "synthetic-orders.csv"
        product_headers = [
            "product_id",
            "product_name",
            "category_name",
            "listed_price",
            "product_status",
            "department_name",
        ]
        product_row = ["SYN-P001", "合成马克杯", "合成家居", "60.00", "在售", "合成部门"]
        if sensitive_product_header:
            product_headers.append("phone")
            product_row.append("13800000000")
        self._write_csv(
            product_path,
            product_headers,
            [
                product_row,
                ["SYN-P002", "合成收纳包", "合成日用", "80.00", "在售", "合成部门"],
                ["SYN-P003", "合成便签", "合成文具", "30.00", "在售", "合成部门"],
            ],
        )
        self._write_csv(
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
                    "2",
                    "60.00",
                    "120.00",
                    "10.00",
                    "110.00",
                    "55.00",
                    "已完成",
                ],
                [
                    "SYN-L002",
                    "SYN-O001",
                    "2026-01-14T10:00:00+08:00",
                    "SYN-P002",
                    "1",
                    "80.00",
                    "80.00",
                    "0.00",
                    "80.00",
                    "31.00",
                    "已完成",
                ],
                [
                    "SYN-L003",
                    "SYN-O002",
                    "2026-01-15T09:30:00+08:00",
                    "SYN-P001",
                    "1",
                    "60.00",
                    "60.00",
                    "0.00",
                    "60.00",
                    "32.00",
                    "已关闭",
                ],
                [
                    "SYN-L004",
                    "SYN-O003",
                    "2026-01-15T14:20:00+08:00",
                    "SYN-P003",
                    "3",
                    "30.00",
                    "90.00",
                    "15.00",
                    "75.00",
                    "35.25",
                    "已完成",
                ],
                [
                    "SYN-L005",
                    "SYN-O004",
                    "2026-01-15T16:40:00+08:00",
                    "SYN-P002",
                    "1",
                    "80.00",
                    "80.00",
                    "0.00",
                    "80.00",
                    "31.00",
                    "已取消",
                ],
            ],
        )
        if duplicate_order_detail:
            with order_path.open("a", encoding="utf-8") as handle:
                handle.write(
                    "SYN-L001,SYN-O001,2026-01-14T10:00:00+08:00,SYN-P001,2,60.00,120.00,10.00,110.00,55.00,已完成\n"
                )
        batch_id, task_id = str(uuid4()), str(uuid4())
        with self.engine.begin() as connection:
            connection.execute(
                import_batch.insert().values(
                    batch_id=batch_id,
                    submitted_by_user_id=SYNTHETIC_USER_ID,
                    batch_type="HISTORICAL_FULL",
                    source_system="public-synthetic",
                    source_export_id=f"synthetic-{task_id}",
                    schema_version=SYNTHETIC_SCHEMA,
                    idempotency_key=hashlib.sha256(task_id.encode("utf-8")).hexdigest(),
                    source_exported_at=None,
                    received_at=self.now,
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
                    created_at=self.now,
                    updated_at=self.now,
                )
            )
            connection.execute(
                import_file.insert(),
                [
                    self._file_values(batch_id, "PRODUCT_MASTER", product_path),
                    self._file_values(batch_id, "ORDER_DETAIL", order_path),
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
                    created_at=self.now,
                    state_changed_at=self.now,
                    claimed_at=None,
                    finished_at=None,
                    failed_from_state=None,
                    failure_code=None,
                    created_by_user_id=SYNTHETIC_USER_ID,
                )
            )
        return task_id

    def _file_values(self, batch_id: str, entity_kind: str, path: Path) -> dict[str, object]:
        return {
            "import_file_id": str(uuid4()),
            "batch_id": batch_id,
            "entity_kind": entity_kind,
            "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "storage_key": f"incoming/{path.name}",
            "storage_state": "incoming",
            "quarantined_at": None,
            "byte_size": path.stat().st_size,
            "created_at": self.now,
        }

    def _create_current_published_version(self) -> str:
        batch_id, task_id, version_id = str(uuid4()), str(uuid4()), str(uuid4())
        with self.engine.begin() as connection:
            connection.execute(
                import_batch.insert().values(
                    batch_id=batch_id,
                    submitted_by_user_id=SYNTHETIC_USER_ID,
                    batch_type="HISTORICAL_FULL",
                    source_system="public-synthetic",
                    source_export_id=f"published-{batch_id}",
                    schema_version=SYNTHETIC_SCHEMA,
                    idempotency_key=hashlib.sha256(batch_id.encode("utf-8")).hexdigest(),
                    source_exported_at=None,
                    received_at=self.now,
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
                    created_at=self.now,
                    updated_at=self.now,
                )
            )
            connection.execute(
                import_task.insert().values(
                    task_id=task_id,
                    correlation_id="00000000-0000-4000-8000-000000000805",
                    batch_id=batch_id,
                    attempt_no=1,
                    recovered_from_task_id=None,
                    manifest_fingerprint="f" * 64,
                    task_type="INGEST_AND_PUBLISH",
                    state="completed",
                    created_at=self.now,
                    state_changed_at=self.now,
                    claimed_at=self.now,
                    finished_at=self.now,
                    failed_from_state=None,
                    failure_code=None,
                    created_by_user_id=SYNTHETIC_USER_ID,
                )
            )
            connection.execute(
                data_version.insert().values(
                    data_version_id=version_id,
                    version_key=f"published-{batch_id}",
                    origin_batch_id=batch_id,
                    schema_version=SYNTHETIC_SCHEMA,
                    source_system="public-synthetic",
                    session_mode="NO_SESSION",
                    data_date_start=None,
                    data_date_end=None,
                    source_exported_at=None,
                    received_at=self.now,
                    visibility_state="published",
                    published_at=self.now,
                    retired_at=None,
                    rejection_reason_code=None,
                    created_at=self.now,
                )
            )
        return version_id

    @staticmethod
    def _write_csv(path: Path, headers: list[str], rows: list[list[str]]) -> None:
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(headers)
            writer.writerows(rows)


if __name__ == "__main__":
    unittest.main()
