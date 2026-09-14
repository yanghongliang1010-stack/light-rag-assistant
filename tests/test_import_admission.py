import asyncio
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select
from starlette.datastructures import UploadFile

from app.auth_bootstrap import AUTH_FOUNDATION_REVISION, app_user, metadata
from app.import_admission import (
    INGEST_QUEUE_NAME,
    INGEST_TASK_NAME,
    CeleryTaskDispatcher,
    ImportAdmissionError,
    ImportAdmissionService,
    ImportSubmission,
    PrivateImportStorage,
    StagedImportFile,
)
from app.import_models import import_batch, import_file, import_task, import_task_checkpoint

ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_USER_ID = "00000000-0000-4000-8000-000000000001"


class RecordingDispatcher:
    def __init__(self, engine) -> None:
        self.engine = engine
        self.task_ids: list[str] = []
        self.saw_committed_task = False

    def dispatch(self, task_id: str) -> None:
        with self.engine.connect() as connection:
            self.saw_committed_task = (
                connection.execute(
                    select(import_task.c.task_id).where(import_task.c.task_id == task_id)
                ).scalar_one()
                == task_id
            )
        self.task_ids.append(task_id)


class FailingDispatcher:
    def dispatch(self, _: str) -> None:
        raise RuntimeError("synthetic broker unavailable")


class ImportAdmissionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "imports.sqlite3"
        self.engine = create_engine(f"sqlite:///{self.database_path}")
        metadata.create_all(self.engine)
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
                    created_at=datetime(2026, 8, 24, tzinfo=UTC),
                    disabled_at=None,
                )
            )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_creates_batch_file_and_pending_task_before_dispatching_only_task_id(self) -> None:
        dispatcher = RecordingDispatcher(self.engine)
        result = ImportAdmissionService(self.engine, dispatcher).admit(
            submitted_by_user_id=SYNTHETIC_USER_ID,
            submission=self._submission(),
            staged_files=[self._file("ORDER_DETAIL", "a" * 64)],
            correlation_id="00000000-0000-4000-8000-000000000803",
            now=datetime(2026, 8, 24, tzinfo=UTC),
        )

        self.assertEqual(result.state, "pending")
        self.assertEqual(result.dispatch_state, "queued")
        self.assertEqual(dispatcher.task_ids, [result.task_id])
        self.assertTrue(dispatcher.saw_committed_task)
        with self.engine.connect() as connection:
            self.assertEqual(
                connection.execute(select(import_batch)).mappings().one()["batch_id"],
                result.batch_id,
            )
            self.assertEqual(
                connection.execute(select(import_file)).mappings().one()["storage_key"],
                "incoming/synthetic.csv",
            )
            task = connection.execute(select(import_task)).mappings().one()
            checkpoint = connection.execute(select(import_task_checkpoint)).mappings().one()
        self.assertEqual(task["task_id"], result.task_id)
        self.assertEqual(task["state"], "pending")
        self.assertEqual(task["attempt_no"], 1)
        self.assertEqual(task["correlation_id"], "00000000-0000-4000-8000-000000000803")
        self.assertEqual(checkpoint["checkpoint_key"], "MANIFEST_LOCKED")
        self.assertEqual(checkpoint["sequence_no"], 10)
        self.assertEqual(checkpoint["summary_json"], {"file_count": 1, "total_byte_count": 12})

    def test_broker_failure_keeps_the_committed_task_pending(self) -> None:
        result = ImportAdmissionService(self.engine, FailingDispatcher()).admit(
            submitted_by_user_id=SYNTHETIC_USER_ID,
            submission=self._submission(),
            staged_files=[self._file("PRODUCT_MASTER", "b" * 64)],
        )

        self.assertEqual(result.dispatch_state, "pending_dispatch")
        with self.engine.connect() as connection:
            self.assertEqual(
                connection.execute(
                    select(import_task.c.state).where(import_task.c.task_id == result.task_id)
                ).scalar_one(),
                "pending",
            )

    def test_submission_validation_rejects_invalid_metadata_and_date_range_before_dispatch(
        self,
    ) -> None:
        service = ImportAdmissionService(self.engine, RecordingDispatcher(self.engine))
        baseline = self._submission()
        cases = (
            (replace(baseline, batch_type="INCREMENTAL"), "BATCH_TYPE_NOT_ALLOWED"),
            (replace(baseline, session_mode="LIVE"), "SESSION_MODE_NOT_ALLOWED"),
            (replace(baseline, source_system=""), "IMPORT_METADATA_REJECTED"),
            (
                replace(
                    baseline,
                    business_date_start=date(2026, 1, 16),
                    business_date_end=date(2026, 1, 14),
                ),
                "IMPORT_DATE_RANGE_REJECTED",
            ),
            (
                replace(baseline, batch_type="DAILY_PARTITION_SNAPSHOT"),
                "DAILY_SNAPSHOT_METADATA_REJECTED",
            ),
            (
                replace(
                    baseline,
                    batch_type="DAILY_PARTITION_SNAPSHOT",
                    business_date_start=date(2026, 1, 14),
                    business_date_end=date(2026, 1, 15),
                ),
                "DAILY_SNAPSHOT_METADATA_REJECTED",
            ),
        )

        for submission, error_code in cases:
            with self.subTest(error_code=error_code):
                with self.assertRaisesRegex(ImportAdmissionError, error_code):
                    service.admit(
                        submitted_by_user_id=SYNTHETIC_USER_ID,
                        submission=submission,
                        staged_files=[self._file("ORDER_DETAIL", "e" * 64)],
                    )

        with self.assertRaisesRegex(ImportAdmissionError, "UPLOAD_FILE_COUNT_REJECTED"):
            service.admit(
                submitted_by_user_id=SYNTHETIC_USER_ID,
                submission=baseline,
                staged_files=[],
            )

    def test_daily_partition_snapshot_with_one_complete_date_is_admitted(self) -> None:
        business_date = date(2026, 1, 14)
        result = ImportAdmissionService(self.engine, RecordingDispatcher(self.engine)).admit(
            submitted_by_user_id=SYNTHETIC_USER_ID,
            submission=replace(
                self._submission(),
                batch_type="DAILY_PARTITION_SNAPSHOT",
                business_date_start=business_date,
                business_date_end=business_date,
                complete_snapshot=True,
            ),
            staged_files=[self._file("ORDER_DETAIL", "f" * 64)],
        )
        self.assertEqual(result.state, "pending")

    def test_private_staging_rejects_not_yet_enabled_entity_kinds(self) -> None:
        storage = PrivateImportStorage(Path(self.temp_dir.name) / "private-inputs")

        for kind in ("INVENTORY_SNAPSHOT", "AFTER_SALE", "REFUND", "COST", "SETTLEMENT"):
            with self.subTest(kind=kind):
                upload = UploadFile(file=BytesIO(b"public synthetic"), filename="facts.csv")
                with self.assertRaisesRegex(ImportAdmissionError, "UPLOAD_ENTITY_KIND_REJECTED"):
                    asyncio.run(storage.stage(upload, entity_kind=kind))

        self.assertFalse(storage.incoming_root.exists())

    def test_domain_entity_kinds_are_admitted_and_stage_their_files(self) -> None:
        storage = PrivateImportStorage(Path(self.temp_dir.name) / "private-inputs")
        for kind in ("EXPENSE_DETAIL", "LEAD_DETAIL", "REFUND_DETAIL"):
            with self.subTest(kind=kind):
                upload = UploadFile(
                    file=BytesIO(b"expense_id,amount\nEXP-10001,1.00\n"),
                    filename=f"{kind.lower()}.csv",
                )
                staged = asyncio.run(storage.stage(upload, entity_kind=kind))
                self.assertTrue(staged.storage_key.startswith("incoming/"))
                self.assertTrue(staged.storage_key.endswith(".csv"))
                self.assertNotIn(kind.lower(), staged.storage_key)

    def test_domain_kind_submission_creates_pending_task_without_redispatch(self) -> None:
        dispatcher = RecordingDispatcher(self.engine)
        service = ImportAdmissionService(self.engine, dispatcher)
        for kind in ("EXPENSE_DETAIL", "LEAD_DETAIL", "REFUND_DETAIL"):
            with self.subTest(kind=kind):
                result = service.admit(
                    submitted_by_user_id=SYNTHETIC_USER_ID,
                    submission=self._submission(),
                    staged_files=[
                        self._file(kind, "b" * 64, storage_key=f"incoming/{kind.lower()}.csv")
                    ],
                    now=datetime(2026, 8, 24, tzinfo=UTC),
                )
                self.assertEqual(result.state, "pending")
        with self.engine.connect() as connection:
            rows = connection.execute(select(import_file)).mappings().all()
        self.assertEqual(
            {row["entity_kind"] for row in rows}, {"EXPENSE_DETAIL", "LEAD_DETAIL", "REFUND_DETAIL"}
        )
        self.assertEqual(len(dispatcher.task_ids), 3)

    def test_private_staging_rejects_unsafe_client_filenames_without_creating_files(self) -> None:
        storage = PrivateImportStorage(Path(self.temp_dir.name) / "private-inputs")

        for filename in ("../orders.csv", "nested/orders.csv", ".hidden.csv", "orders\n.csv"):
            with self.subTest(filename=repr(filename)):
                upload = UploadFile(file=BytesIO(b"public synthetic"), filename=filename)
                with self.assertRaisesRegex(ImportAdmissionError, "UPLOAD_NAME_REJECTED"):
                    asyncio.run(storage.stage(upload, entity_kind="ORDER_DETAIL"))

        self.assertFalse(storage.incoming_root.exists())

    def test_private_staging_removes_partial_file_when_size_limit_is_exceeded(self) -> None:
        storage = PrivateImportStorage(Path(self.temp_dir.name) / "private-inputs")
        upload = UploadFile(file=BytesIO(b"12345"), filename="orders.csv")

        with (
            patch("app.import_admission.MAX_IMPORT_FILE_BYTES", 4),
            self.assertRaisesRegex(ImportAdmissionError, "UPLOAD_SIZE_REJECTED"),
        ):
            asyncio.run(storage.stage(upload, entity_kind="ORDER_DETAIL"))

        self.assertEqual(list(storage.incoming_root.iterdir()), [])

    def test_same_manifest_and_business_dates_reuses_existing_batch_without_redispatching(
        self,
    ) -> None:
        dispatcher = RecordingDispatcher(self.engine)
        service = ImportAdmissionService(self.engine, dispatcher)
        first = service.admit(
            submitted_by_user_id=SYNTHETIC_USER_ID,
            submission=self._submission(
                business_date_start=date(2026, 1, 14), business_date_end=date(2026, 1, 15)
            ),
            staged_files=[self._file("ORDER_DETAIL", "c" * 64, storage_key="incoming/first.csv")],
        )
        duplicate = service.admit(
            submitted_by_user_id=SYNTHETIC_USER_ID,
            submission=self._submission(
                business_date_start=date(2026, 1, 14), business_date_end=date(2026, 1, 15)
            ),
            staged_files=[self._file("ORDER_DETAIL", "c" * 64, storage_key="incoming/retry.csv")],
        )

        self.assertEqual(duplicate.batch_id, first.batch_id)
        self.assertEqual(duplicate.task_id, first.task_id)
        self.assertEqual(duplicate.dispatch_state, "already_accepted")
        self.assertTrue(duplicate.reused)
        self.assertEqual(dispatcher.task_ids, [first.task_id])
        with self.engine.connect() as connection:
            self.assertEqual(len(connection.execute(select(import_batch)).all()), 1)
            self.assertEqual(len(connection.execute(select(import_file)).all()), 1)
            self.assertEqual(len(connection.execute(select(import_task)).all()), 1)

    def test_concurrent_identical_submissions_create_one_batch_and_one_dispatch(self) -> None:
        dispatcher = RecordingDispatcher(self.engine)
        service = ImportAdmissionService(self.engine, dispatcher)

        def submit(storage_key: str):
            return service.admit(
                submitted_by_user_id=SYNTHETIC_USER_ID,
                submission=self._submission(
                    business_date_start=date(2026, 1, 14),
                    business_date_end=date(2026, 1, 15),
                ),
                staged_files=[self._file("ORDER_DETAIL", "f" * 64, storage_key=storage_key)],
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            first, second = list(
                executor.map(submit, ("incoming/concurrent-one.csv", "incoming/concurrent-two.csv"))
            )

        self.assertEqual(first.batch_id, second.batch_id)
        self.assertEqual(first.task_id, second.task_id)
        self.assertEqual(sorted((first.reused, second.reused)), [False, True])
        self.assertEqual(
            dispatcher.task_ids, [first.task_id if not first.reused else second.task_id]
        )
        with self.engine.connect() as connection:
            self.assertEqual(len(connection.execute(select(import_batch)).all()), 1)
            self.assertEqual(len(connection.execute(select(import_file)).all()), 1)
            self.assertEqual(len(connection.execute(select(import_task)).all()), 1)

    def test_same_manifest_with_different_business_dates_creates_a_new_batch(self) -> None:
        dispatcher = RecordingDispatcher(self.engine)
        service = ImportAdmissionService(self.engine, dispatcher)
        first = service.admit(
            submitted_by_user_id=SYNTHETIC_USER_ID,
            submission=self._submission(
                business_date_start=date(2026, 1, 14), business_date_end=date(2026, 1, 14)
            ),
            staged_files=[self._file("ORDER_DETAIL", "d" * 64, storage_key="incoming/day-one.csv")],
        )
        revised_range = service.admit(
            submitted_by_user_id=SYNTHETIC_USER_ID,
            submission=self._submission(
                business_date_start=date(2026, 1, 15), business_date_end=date(2026, 1, 15)
            ),
            staged_files=[self._file("ORDER_DETAIL", "d" * 64, storage_key="incoming/day-two.csv")],
        )

        self.assertNotEqual(revised_range.batch_id, first.batch_id)
        self.assertFalse(revised_range.reused)
        self.assertEqual(dispatcher.task_ids, [first.task_id, revised_range.task_id])

    def test_celery_message_contains_only_one_canonical_task_id(self) -> None:
        dispatcher = CeleryTaskDispatcher("redis://127.0.0.1:6379/0")
        dispatcher.celery.send_task = Mock()
        task_id = "00000000-0000-4000-8000-000000000002"

        dispatcher.dispatch(task_id)

        dispatcher.celery.send_task.assert_called_once_with(
            INGEST_TASK_NAME,
            args=[task_id],
            kwargs={},
            queue=INGEST_QUEUE_NAME,
        )
        with self.assertRaises(ValueError):
            dispatcher.dispatch("file=/private/incoming/orders.csv")

    def test_alembic_head_contains_the_import_admission_tables(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "migrated.sqlite3"
            config = Config(str(ROOT / "alembic.ini"))
            config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
            command.upgrade(config, "head")
            engine = create_engine(f"sqlite:///{database_path}")
            with engine.connect() as connection:
                self.assertEqual(
                    connection.exec_driver_sql(
                        "SELECT version_num FROM alembic_version"
                    ).scalar_one(),
                    "0029_product_inventory_tool_registration",
                )
                names = {
                    row[0]
                    for row in connection.exec_driver_sql(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    )
                }
        self.assertTrue(
            {
                "import_batch",
                "import_file",
                "import_task",
                "import_task_checkpoint",
                "import_failure_report",
                "knowledge_document",
                "chat_session_context",
                "knowledge_document_version",
                "knowledge_base_version",
                "knowledge_base_member",
                # 阶段 14：多业务域事实表
                "expense_detail_fact",
                "lead_pipeline_fact",
                "refund_detail_fact",
                "agent_definition",
                "workflow_definition",
            }
            <= names
        )

    @staticmethod
    def _submission(
        *, business_date_start: date | None = None, business_date_end: date | None = None
    ) -> ImportSubmission:
        return ImportSubmission(
            source_system="synthetic-source",
            source_export_id="synthetic-export-001",
            schema_version="synthetic-v1",
            authorization_scope_ref="synthetic-local-only",
            business_date_start=business_date_start,
            business_date_end=business_date_end,
        )

    @staticmethod
    def _file(
        entity_kind: str, digest: str, *, storage_key: str = "incoming/synthetic.csv"
    ) -> StagedImportFile:
        return StagedImportFile(
            entity_kind=entity_kind,
            file_sha256=digest,
            storage_key=storage_key,
            byte_size=12,
        )


if __name__ == "__main__":
    unittest.main()
