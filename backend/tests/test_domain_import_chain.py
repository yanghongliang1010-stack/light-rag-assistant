# =============================================================================
# QA Core 模块说明：backend/tests/test_domain_import_chain.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""阶段 14 多业务域导入链：单实体批次校验、事实落地与发布回归。"""

from __future__ import annotations

import csv
import hashlib
import tempfile
import unittest
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

from app import (
    execution_records,  # noqa: F401 - register shared execution FK before metadata.create_all
)
from app.auth_bootstrap import app_user, metadata
from app.import_models import (
    data_version,
    expense_detail_fact,
    import_batch,
    import_file,
    import_task,
    import_task_checkpoint,
    inventory_snapshot_fact,
    lead_pipeline_fact,
    refund_detail_fact,
)
from app.ingestion_worker import MANUAL_INVENTORY_SCHEMA_VERSION, IngestionWorker
from app.query_versions import resolve_current_published_data_version
from sqlalchemy import create_engine, select

SYNTHETIC_USER_ID = "00000000-0000-4000-8000-000000000001"
SYNTHETIC_SCHEMA = "qa-core-public-example-v1"

DOMAIN_SPECS = {
    "EXPENSE_DETAIL": {
        "source_system": "public-synthetic-finance",
        "headers": [
            "expense_id",
            "expense_category",
            "department_name",
            "expense_status",
            "applied_at",
            "recorded_expense_amount",
        ],
        "rows": [
            ["EXP-10001", "差旅", "销售部", "已报销", "2026-01-15T09:30:00+08:00", "860.00"],
            ["EXP-10002", "办公", "市场部", "处理中", "2026-01-15T11:00:00+08:00", "120.00"],
            ["EXP-10003", "差旅", "销售部", "已入账", "2026-01-16T14:00:00+08:00", "540.00"],
        ],
        "fact_table": expense_detail_fact,
        "checkpoint": "EXPENSE_FACTS_STAGED",
    },
    "LEAD_DETAIL": {
        "source_system": "public-synthetic-crm",
        "headers": [
            "lead_id",
            "lead_stage",
            "source_channel",
            "owner_region",
            "status",
            "created_at",
            "pipeline_amount",
        ],
        "rows": [
            [
                "LEAD-10001",
                "商机",
                "官网",
                "华东",
                "已确认",
                "2026-01-15T10:00:00+08:00",
                "25000.00",
            ],
            [
                "LEAD-10002",
                "商机",
                "展会",
                "华南",
                "跟进中",
                "2026-01-15T10:00:00+08:00",
                "18000.00",
            ],
            [
                "LEAD-10003",
                "商机",
                "官网",
                "华东",
                "已确认",
                "2026-01-16T10:00:00+08:00",
                "12000.00",
            ],
        ],
        "fact_table": lead_pipeline_fact,
        "checkpoint": "LEAD_FACTS_STAGED",
    },
    "REFUND_DETAIL": {
        "source_system": "public-synthetic-refund",
        "headers": [
            "refund_id",
            "order_id",
            "refund_status",
            "refund_reason_code",
            "applied_at",
            "refund_amount",
        ],
        "rows": [
            [
                "RFD-10001",
                "ORD-10001",
                "退款完成",
                "七天无理由",
                "2026-01-15T10:00:00+08:00",
                "110.00",
            ],
            ["RFD-10002", "ORD-10002", "处理中", "商品破损", "2026-01-15T10:00:00+08:00", "80.00"],
            [
                "RFD-10003",
                "ORD-10003",
                "已关闭",
                "七天无理由",
                "2026-01-16T10:00:00+08:00",
                "60.00",
            ],
        ],
        "fact_table": refund_detail_fact,
        "checkpoint": "REFUND_FACTS_STAGED",
    },
    "INVENTORY_SNAPSHOT": {
        "source_system": "manual-inventory-synthetic",
        "schema_version": MANUAL_INVENTORY_SCHEMA_VERSION,
        "headers": [
            "snapshot_at",
            "product_id",
            "available_stock",
            "locked_stock",
            "in_transit_stock",
        ],
        "rows": [
            ["2026-01-15T09:30:00+08:00", "SYN-P001", "18", "2", "4"],
            ["2026-01-15T09:30:00+08:00", "SYN-P002", "6", "0", "1"],
        ],
        "fact_table": inventory_snapshot_fact,
        "checkpoint": "INVENTORY_FACTS_STAGED",
    },
}


class DomainImportChainTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.private_root = Path(self.temp_dir.name) / "private"
        self.incoming = self.private_root / "incoming"
        self.incoming.mkdir(parents=True)
        self.engine = create_engine(f"sqlite:///{Path(self.temp_dir.name) / 'domain.sqlite3'}")
        metadata.create_all(self.engine)
        self.now = datetime(2026, 9, 10, tzinfo=UTC)
        with self.engine.begin() as connection:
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

    def test_domain_batch_publishes_facts_with_staged_checkpoint(self) -> None:
        for kind in ("EXPENSE_DETAIL", "LEAD_DETAIL", "REFUND_DETAIL"):
            with self.subTest(kind=kind):
                task_id = self._create_domain_task(kind)
                result = IngestionWorker(self.engine, self.private_root).run(task_id, now=self.now)
                self.assertEqual(result.state, "completed", kind)
                spec = DOMAIN_SPECS[kind]
                current = resolve_current_published_data_version(
                    self.engine, source_system=spec["source_system"]
                )
                with self.engine.connect() as connection:
                    checkpoint_keys = set(
                        connection.execute(
                            select(import_task_checkpoint.c.checkpoint_key).where(
                                import_task_checkpoint.c.task_id == task_id
                            )
                        ).scalars()
                    )
                self.assertIsNotNone(current)
                self.assertEqual(str(current["data_version_id"]), result.candidate_data_version_id)
                self.assertIn(spec["checkpoint"], checkpoint_keys)
                self.assertIn("RECONCILIATION_PASSED", checkpoint_keys)

    def test_second_publication_for_same_domain_retires_prior_version(self) -> None:
        first_task = self._create_domain_task("EXPENSE_DETAIL")
        IngestionWorker(self.engine, self.private_root).run(first_task, now=self.now)
        second_task = self._create_domain_task("EXPENSE_DETAIL", extra_id="EXP-10999")
        result = IngestionWorker(self.engine, self.private_root).run(second_task, now=self.now)
        self.assertEqual(result.state, "completed")
        with self.engine.connect() as connection:
            versions = connection.execute(select(data_version)).mappings().all()
        current_published = [
            v for v in versions if v["visibility_state"] == "published" and v["retired_at"] is None
        ]
        self.assertEqual(len(current_published), 1)
        self.assertEqual(current_published[0]["data_version_id"], result.candidate_data_version_id)
        self.assertEqual(sum(1 for v in versions if v["visibility_state"] == "published"), 2)

    def test_mixed_domain_kinds_are_rejected(self) -> None:
        task_id = self._create_domain_task("EXPENSE_DETAIL", extra_kind="LEAD_DETAIL")
        result = IngestionWorker(self.engine, self.private_root).run(task_id, now=self.now)
        self.assertEqual(result.state, "failed")
        with self.engine.connect() as connection:
            task = connection.execute(select(import_task)).mappings().one()
            facts = connection.execute(select(expense_detail_fact)).all()
        self.assertEqual(task["failure_code"], "REQUIRED_FILES_MISSING")
        self.assertEqual(facts, [])

    def test_duplicate_domain_id_is_rejected_without_facts(self) -> None:
        task_id = self._create_domain_task("REFUND_DETAIL", duplicate=True)
        result = IngestionWorker(self.engine, self.private_root).run(task_id, now=self.now)
        self.assertEqual(result.state, "failed")
        with self.engine.connect() as connection:
            task = connection.execute(select(import_task)).mappings().one()
            facts = connection.execute(select(refund_detail_fact)).all()
        self.assertEqual(task["failure_code"], "DUPLICATE_REFUND_ID")
        self.assertEqual(facts, [])

    def test_daily_partition_domain_batch_is_rejected(self) -> None:
        task_id = self._create_domain_task("LEAD_DETAIL", batch_type="DAILY_PARTITION_SNAPSHOT")
        result = IngestionWorker(self.engine, self.private_root).run(task_id, now=self.now)
        self.assertEqual(result.state, "failed")
        with self.engine.connect() as connection:
            task = connection.execute(select(import_task)).mappings().one()
        self.assertEqual(task["failure_code"], "BATCH_TYPE_NOT_ALLOWED")

    def test_forbidden_header_in_domain_file_is_rejected(self) -> None:
        task_id = self._create_domain_task("EXPENSE_DETAIL", sensitive=True)
        result = IngestionWorker(self.engine, self.private_root).run(task_id, now=self.now)
        self.assertEqual(result.state, "failed")
        with self.engine.connect() as connection:
            task = connection.execute(select(import_task)).mappings().one()
        self.assertEqual(task["failure_code"], "SENSITIVE_FIELD_REJECTED")

    def test_negative_domain_amount_is_rejected(self) -> None:
        task_id = self._create_domain_task("EXPENSE_DETAIL", negative=True)
        result = IngestionWorker(self.engine, self.private_root).run(task_id, now=self.now)
        self.assertEqual(result.state, "failed")
        with self.engine.connect() as connection:
            task = connection.execute(select(import_task)).mappings().one()
        self.assertEqual(task["failure_code"], "MONEY_FIELD_INVALID")

    def test_manual_inventory_snapshot_publishes_only_after_single_day_validation(self) -> None:
        task_id = self._create_domain_task(
            "INVENTORY_SNAPSHOT",
            batch_type="DAILY_PARTITION_SNAPSHOT",
        )

        result = IngestionWorker(self.engine, self.private_root).run(task_id, now=self.now)

        self.assertEqual(result.state, "completed")
        with self.engine.connect() as connection:
            facts = connection.execute(select(inventory_snapshot_fact)).mappings().all()
            checkpoints = set(
                connection.execute(
                    select(import_task_checkpoint.c.checkpoint_key).where(
                        import_task_checkpoint.c.task_id == task_id
                    )
                ).scalars()
            )
        self.assertEqual(len(facts), 2)
        self.assertEqual({item["available_stock"] for item in facts}, {6, 18})
        self.assertIn("INVENTORY_FACTS_STAGED", checkpoints)
        self.assertIsNotNone(
            resolve_current_published_data_version(
                self.engine, source_system="manual-inventory-synthetic"
            )
        )

    def test_inventory_snapshot_rejects_duplicate_product_or_negative_stock(self) -> None:
        for kwargs, expected_code in (
            ({"duplicate": True}, "DUPLICATE_INVENTORY_PRODUCT_ID"),
            ({"negative": True}, "INVENTORY_STOCK_NEGATIVE"),
        ):
            with self.subTest(expected_code=expected_code):
                task_id = self._create_domain_task(
                    "INVENTORY_SNAPSHOT",
                    batch_type="DAILY_PARTITION_SNAPSHOT",
                    **kwargs,
                )
                result = IngestionWorker(self.engine, self.private_root).run(task_id, now=self.now)
                self.assertEqual(result.state, "failed")
                with self.engine.connect() as connection:
                    task = (
                        connection.execute(
                            select(import_task).where(import_task.c.task_id == task_id)
                        )
                        .mappings()
                        .one()
                    )
                    facts = connection.execute(select(inventory_snapshot_fact)).all()
                self.assertEqual(task["failure_code"], expected_code)
                self.assertEqual(facts, [])

    def _create_domain_task(
        self,
        kind: str,
        *,
        duplicate: bool = False,
        sensitive: bool = False,
        negative: bool = False,
        extra_id: str | None = None,
        extra_kind: str | None = None,
        batch_type: str = "HISTORICAL_FULL",
    ) -> str:
        spec = DOMAIN_SPECS[kind]
        is_inventory_snapshot = kind == "INVENTORY_SNAPSHOT"
        business_date = date(2026, 1, 15) if is_inventory_snapshot else None
        csv_path = self.incoming / f"synthetic-{kind.lower()}-{uuid4().hex[:8]}.csv"
        headers = list(spec["headers"])
        rows = [list(row) for row in spec["rows"]]
        if sensitive:
            headers.append("phone")
            for row in rows:
                row.append("13800000000")
        if negative:
            rows[0][-1] = "-100" if is_inventory_snapshot else "-100.00"
        if duplicate:
            rows.append(list(rows[0]))
        if extra_id:
            extra_row = list(rows[0])
            extra_row[0] = extra_id
            rows.append(extra_row)
        self._write_csv(csv_path, headers, rows)
        kinds = [kind]
        if extra_kind:
            extra_path = self.incoming / f"synthetic-{extra_kind.lower()}-{uuid4().hex[:8]}.csv"
            self._write_csv(
                extra_path,
                list(DOMAIN_SPECS[extra_kind]["headers"]),
                [list(r) for r in DOMAIN_SPECS[extra_kind]["rows"]],
            )
            kinds.append(extra_kind)
        batch_id, task_id = str(uuid4()), str(uuid4())
        with self.engine.begin() as connection:
            connection.execute(
                import_batch.insert().values(
                    batch_id=batch_id,
                    submitted_by_user_id=SYNTHETIC_USER_ID,
                    batch_type=batch_type,
                    source_system=spec["source_system"],
                    source_export_id=f"synthetic-{task_id}",
                    schema_version=spec.get("schema_version", SYNTHETIC_SCHEMA),
                    idempotency_key=hashlib.sha256(task_id.encode("utf-8")).hexdigest(),
                    source_exported_at=None,
                    received_at=self.now,
                    time_basis="business_date",
                    timezone="Asia/Shanghai",
                    currency="CNY",
                    session_mode="NO_SESSION",
                    business_date_start=business_date,
                    business_date_end=business_date,
                    complete_snapshot=True,
                    previous_cursor=None,
                    current_cursor=None,
                    authorization_scope_ref="public-domain-test-v1",
                    created_at=self.now,
                    updated_at=self.now,
                )
            )
            paths = {kind: csv_path}
            if extra_kind:
                paths[extra_kind] = extra_path
            connection.execute(
                import_file.insert(),
                [self._file_values(batch_id, file_kind, paths[file_kind]) for file_kind in kinds],
            )
            connection.execute(
                import_task.insert().values(
                    task_id=task_id,
                    correlation_id="00000000-0000-4000-8000-000000000901",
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

    def _write_csv(self, path: Path, headers: list[str], rows: list[list[str]]) -> None:
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(headers)
            writer.writerows(rows)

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


if __name__ == "__main__":
    unittest.main()
