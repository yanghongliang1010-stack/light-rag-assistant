# =============================================================================
# QA Core 模块说明：backend/tests/test_import_preview_and_actions.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import asyncio
import tempfile
import unittest
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

from app import (
    execution_records,  # noqa: F401 - register shared execution FK before metadata.create_all
)
from app.auth_bootstrap import app_user, metadata
from app.import_actions import ImportTaskActionError, ImportTaskActionService
from app.import_models import (
    import_batch,
    import_failure_report,
    import_file,
    import_task,
    import_task_checkpoint,
)
from app.import_preview import ImportPreviewError, preview_import_files
from app.ingestion_worker import (
    INVENTORY_HEADERS,
    MANUAL_INVENTORY_SCHEMA_VERSION,
    ORDER_HEADERS,
    PRODUCT_HEADERS,
    PUBLIC_SYNTHETIC_SCHEMA_VERSION,
)
from sqlalchemy import create_engine, select
from starlette.datastructures import UploadFile

OWNER_ID = "00000000-0000-4000-8000-000000000001"
OTHER_ID = "00000000-0000-4000-8000-000000000002"
BATCH_ID = "00000000-0000-4000-8000-000000000010"
FAILED_TASK_ID = "00000000-0000-4000-8000-000000000011"
PENDING_TASK_ID = "00000000-0000-4000-8000-000000000012"
PENDING_BATCH_ID = "00000000-0000-4000-8000-000000000014"
NOW = datetime(2026, 9, 14, tzinfo=UTC)


class RecordingDispatcher:
    def __init__(self) -> None:
        self.task_ids: list[str] = []

    def dispatch(self, task_id: str) -> None:
        self.task_ids.append(task_id)


def csv_upload(headers: set[str], *, filename: str = "synthetic.csv") -> UploadFile:
    content = ",".join(sorted(headers)) + "\n" + ",".join("x" for _ in headers) + "\n"
    return UploadFile(file=BytesIO(content.encode("utf-8")), filename=filename)


class ImportPreviewTests(unittest.TestCase):
    def test_valid_retail_preview_only_returns_aggregate_mapping_report(self) -> None:
        result = asyncio.run(
            preview_import_files(
                files=[csv_upload(PRODUCT_HEADERS), csv_upload(ORDER_HEADERS)],
                entity_kinds=["PRODUCT_MASTER", "ORDER_DETAIL"],
                schema_version=PUBLIC_SYNTHETIC_SCHEMA_VERSION,
            )
        )

        self.assertTrue(result.valid)
        self.assertTrue(result.dry_run)
        self.assertEqual(len(result.file_results), 2)
        self.assertTrue(all(item.preview_state == "ready" for item in result.file_results))
        self.assertIn("PREVIEW_NOT_PERSISTED", result.quality_checks)
        self.assertNotIn("product_id", str(result))

    def test_schema_drift_is_reported_without_echoing_source_headers(self) -> None:
        headers = set(PRODUCT_HEADERS)
        headers.remove("product_name")
        headers.add("unexpected_source_column")
        result = asyncio.run(
            preview_import_files(
                files=[csv_upload(headers), csv_upload(ORDER_HEADERS)],
                entity_kinds=["PRODUCT_MASTER", "ORDER_DETAIL"],
                schema_version=PUBLIC_SYNTHETIC_SCHEMA_VERSION,
            )
        )

        product = result.file_results[0]
        self.assertFalse(result.valid)
        self.assertEqual(product.preview_state, "needs_mapping")
        self.assertEqual(product.missing_field_count, 1)
        self.assertEqual(product.unexpected_field_count, 1)
        self.assertNotIn("unexpected_source_column", str(result))

    def test_preview_rejects_xlsx_before_any_persistent_operation(self) -> None:
        with self.assertRaisesRegex(ImportPreviewError, "PREVIEW_CSV_REQUIRED"):
            asyncio.run(
                preview_import_files(
                    files=[csv_upload(PRODUCT_HEADERS, filename="synthetic.xlsx")],
                    entity_kinds=["PRODUCT_MASTER"],
                    schema_version=PUBLIC_SYNTHETIC_SCHEMA_VERSION,
                )
            )

    def test_inventory_snapshot_preview_accepts_one_manual_csv_without_raw_rows(self) -> None:
        result = asyncio.run(
            preview_import_files(
                files=[csv_upload(INVENTORY_HEADERS)],
                entity_kinds=["INVENTORY_SNAPSHOT"],
                schema_version=MANUAL_INVENTORY_SCHEMA_VERSION,
            )
        )

        self.assertTrue(result.valid)
        self.assertEqual(len(result.file_results), 1)
        self.assertEqual(result.file_results[0].entity_kind, "INVENTORY_SNAPSHOT")
        self.assertNotIn("snapshot_at", str(result))


class ImportTaskActionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.engine = create_engine(f"sqlite:///{Path(self.temp_dir.name) / 'actions.sqlite3'}")
        metadata.create_all(self.engine)
        self.dispatcher = RecordingDispatcher()
        with self.engine.begin() as connection:
            for user_id in (OWNER_ID, OTHER_ID):
                connection.execute(
                    app_user.insert().values(
                        user_id=user_id,
                        login_name=f"synthetic-{user_id[-1]}",
                        password_hash="synthetic-hash",
                        account_state="active",
                        failed_login_count=0,
                        locked_until=None,
                        created_at=NOW,
                        disabled_at=None,
                    )
                )
            connection.execute(
                import_batch.insert().values(
                    batch_id=BATCH_ID,
                    submitted_by_user_id=OWNER_ID,
                    batch_type="HISTORICAL_FULL",
                    source_system="public-synthetic",
                    source_export_id="actions-v1",
                    schema_version=PUBLIC_SYNTHETIC_SCHEMA_VERSION,
                    idempotency_key="a" * 64,
                    source_exported_at=None,
                    received_at=NOW,
                    time_basis="SOURCE_LOCAL_UNKNOWN",
                    timezone=None,
                    currency=None,
                    session_mode="NO_SESSION",
                    business_date_start=None,
                    business_date_end=None,
                    complete_snapshot=True,
                    previous_cursor=None,
                    current_cursor=None,
                    authorization_scope_ref="public-synthetic-only",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            connection.execute(
                import_file.insert().values(
                    import_file_id="00000000-0000-4000-8000-000000000013",
                    batch_id=BATCH_ID,
                    entity_kind="PRODUCT_MASTER",
                    file_sha256="b" * 64,
                    storage_key="incoming/synthetic.csv",
                    storage_state="incoming",
                    quarantined_at=None,
                    byte_size=12,
                    created_at=NOW,
                )
            )
            connection.execute(
                import_batch.insert().values(
                    batch_id=PENDING_BATCH_ID,
                    submitted_by_user_id=OWNER_ID,
                    batch_type="HISTORICAL_FULL",
                    source_system="public-synthetic",
                    source_export_id="actions-pending-v1",
                    schema_version=PUBLIC_SYNTHETIC_SCHEMA_VERSION,
                    idempotency_key="d" * 64,
                    source_exported_at=None,
                    received_at=NOW,
                    time_basis="SOURCE_LOCAL_UNKNOWN",
                    timezone=None,
                    currency=None,
                    session_mode="NO_SESSION",
                    business_date_start=None,
                    business_date_end=None,
                    complete_snapshot=True,
                    previous_cursor=None,
                    current_cursor=None,
                    authorization_scope_ref="public-synthetic-only",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            self._insert_task(connection, FAILED_TASK_ID, "failed", 1, "CSV_SCHEMA_MISMATCH")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _insert_task(
        self,
        connection,
        task_id: str,
        state: str,
        attempt_no: int,
        failure_code: str | None,
        batch_id: str = BATCH_ID,
    ) -> None:
        connection.execute(
            import_task.insert().values(
                task_id=task_id,
                correlation_id=None,
                batch_id=batch_id,
                attempt_no=attempt_no,
                recovered_from_task_id=None,
                manifest_fingerprint="c" * 64,
                task_type="INGEST_AND_PUBLISH",
                state=state,
                created_at=NOW,
                state_changed_at=NOW,
                claimed_at=None,
                finished_at=NOW if state == "failed" else None,
                failed_from_state="validating" if state == "failed" else None,
                failure_code=failure_code,
                created_by_user_id=OWNER_ID,
            )
        )

    def test_retry_creates_a_new_attempt_and_dispatches_only_its_id(self) -> None:
        result = ImportTaskActionService(self.engine, self.dispatcher).retry_failed(
            task_id=FAILED_TASK_ID, user_id=OWNER_ID, now=NOW
        )

        self.assertEqual(result.state, "pending")
        self.assertEqual(result.dispatch_state, "queued")
        self.assertEqual(self.dispatcher.task_ids, [result.task_id])
        with self.engine.connect() as connection:
            retry = (
                connection.execute(
                    select(import_task).where(import_task.c.task_id == result.task_id)
                )
                .mappings()
                .one()
            )
            checkpoint = (
                connection.execute(
                    select(import_task_checkpoint).where(
                        import_task_checkpoint.c.task_id == result.task_id
                    )
                )
                .mappings()
                .one()
            )
        self.assertEqual(retry["attempt_no"], 2)
        self.assertEqual(retry["recovered_from_task_id"], FAILED_TASK_ID)
        self.assertEqual(checkpoint["summary_json"], {"file_count": 1, "total_byte_count": 12})

    def test_cancel_only_allows_the_owner_before_worker_claim(self) -> None:
        with self.engine.begin() as connection:
            self._insert_task(
                connection,
                PENDING_TASK_ID,
                "pending",
                1,
                None,
                batch_id=PENDING_BATCH_ID,
            )
        actions = ImportTaskActionService(self.engine, self.dispatcher)
        with self.assertRaisesRegex(ImportTaskActionError, "IMPORT_TASK_NOT_FOUND"):
            actions.cancel_pending(task_id=PENDING_TASK_ID, user_id=OTHER_ID, now=NOW)
        result = actions.cancel_pending(task_id=PENDING_TASK_ID, user_id=OWNER_ID, now=NOW)
        self.assertEqual(result.dispatch_state, "cancelled")
        with self.engine.connect() as connection:
            task = (
                connection.execute(
                    select(import_task).where(import_task.c.task_id == PENDING_TASK_ID)
                )
                .mappings()
                .one()
            )
            report = (
                connection.execute(
                    select(import_failure_report).where(
                        import_failure_report.c.task_id == PENDING_TASK_ID
                    )
                )
                .mappings()
                .one()
            )
        self.assertEqual(task["state"], "failed")
        self.assertEqual(task["failure_code"], "CANCELLED_BY_OWNER")
        self.assertEqual(report["error_category"], "import_contract")
        with self.assertRaisesRegex(ImportTaskActionError, "IMPORT_RETRY_NOT_AVAILABLE"):
            actions.retry_failed(task_id=PENDING_TASK_ID, user_id=OWNER_ID, now=NOW)


if __name__ == "__main__":
    unittest.main()
