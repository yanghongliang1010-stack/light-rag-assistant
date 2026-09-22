# =============================================================================
# QA Core 模块说明：backend/tests/test_import_metrics.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from app.auth_bootstrap import metadata
from app.import_metrics import ImportMetricsService
from app.import_models import import_task
from app.main import app, import_metrics_snapshot
from sqlalchemy import create_engine

NOW = datetime(2026, 8, 24, 12, 0, tzinfo=UTC)


class ImportMetricsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        database_path = Path(self.temporary_directory.name) / "import-metrics.sqlite3"
        self.engine = create_engine(f"sqlite:///{database_path}")
        metadata.create_all(self.engine)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_snapshot_aggregates_terminal_rates_queue_depth_and_oldest_pending_age(self) -> None:
        self._insert_task(
            "00000000-0000-4000-8000-000000000101", "completed", NOW - timedelta(minutes=5)
        )
        self._insert_task(
            "00000000-0000-4000-8000-000000000102", "completed", NOW - timedelta(minutes=4)
        )
        self._insert_task(
            "00000000-0000-4000-8000-000000000103", "failed", NOW - timedelta(minutes=3)
        )
        self._insert_task(
            "00000000-0000-4000-8000-000000000104", "pending", NOW - timedelta(seconds=125)
        )
        self._insert_task(
            "00000000-0000-4000-8000-000000000105", "processing", NOW - timedelta(seconds=40)
        )

        snapshot = ImportMetricsService(self.engine).snapshot(now=NOW)

        self.assertEqual(snapshot.completed_task_count, 2)
        self.assertEqual(snapshot.failed_task_count, 1)
        self.assertEqual(snapshot.terminal_task_count, 3)
        self.assertEqual(snapshot.success_rate, round(2 / 3, 4))
        self.assertEqual(snapshot.failure_rate, round(1 / 3, 4))
        self.assertEqual(snapshot.queue_depth, 1)
        self.assertEqual(snapshot.active_task_count, 1)
        self.assertEqual(snapshot.oldest_pending_seconds, 125)
        self.assertEqual(
            snapshot.state_counts,
            {
                "pending": 1,
                "validating": 0,
                "processing": 1,
                "indexing": 0,
                "completed": 2,
                "failed": 1,
            },
        )

    def test_empty_snapshot_has_zero_terminal_rates_and_no_pending_age(self) -> None:
        snapshot = ImportMetricsService(self.engine).snapshot(now=NOW)

        self.assertEqual(snapshot.terminal_task_count, 0)
        self.assertEqual(snapshot.success_rate, 0.0)
        self.assertEqual(snapshot.failure_rate, 0.0)
        self.assertEqual(snapshot.queue_depth, 0)
        self.assertIsNone(snapshot.oldest_pending_seconds)

    def test_api_snapshot_uses_configured_task_database_and_exposes_no_task_identifier(
        self,
    ) -> None:
        self._insert_task("00000000-0000-4000-8000-000000000106", "failed", NOW)
        admission = type("Admission", (), {"engine": self.engine})()

        with patch("app.main.import_admission", (admission, object())):
            paths = {route.path for route in app.routes}
            response = import_metrics_snapshot()

        self.assertIn("/api/v1/system/metrics/imports", paths)
        self.assertEqual(response["failed_task_count"], 1)
        self.assertNotIn("task_id", str(response))
        self.assertNotIn("batch_id", str(response))
        self.assertNotIn("failure_code", str(response))

    def _insert_task(self, task_id: str, state: str, state_changed_at: datetime) -> None:
        with self.engine.begin() as connection:
            connection.execute(
                import_task.insert().values(
                    task_id=task_id,
                    correlation_id=None,
                    batch_id=f"00000000-0000-4000-8000-{task_id[-12:]}",
                    attempt_no=1,
                    recovered_from_task_id=None,
                    manifest_fingerprint="a" * 64,
                    task_type="INGEST_AND_PUBLISH",
                    state=state,
                    created_at=state_changed_at,
                    state_changed_at=state_changed_at,
                    claimed_at=None,
                    finished_at=state_changed_at if state in {"completed", "failed"} else None,
                    failed_from_state="validating" if state == "failed" else None,
                    failure_code="SYNTHETIC_SAFE_FAILURE" if state == "failed" else None,
                    created_by_user_id="00000000-0000-4000-8000-000000000001",
                )
            )
