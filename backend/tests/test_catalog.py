"""公开合成商品目录：录入、预览绑定、实际 Worker 与原子发布。"""

import hashlib
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from app.auth_bootstrap import app_user
from app.catalog_csv import (
    DEFAULT_CATALOG_SOURCE,
    PRODUCT_CATALOG_SCHEMA,
    CatalogError,
    parse_catalog_csv,
)
from app.catalog_models import catalog_preview
from app.catalog_service import CatalogService, catalog_version_source
from app.import_admission import ImportAdmissionService, ImportSubmission, StagedImportFile
from app.import_models import data_version, import_batch, import_task
from app.ingestion_worker import IngestionWorker
from sqlalchemy import create_engine, select, update

OWNER = "00000000-0000-4000-8000-000000000001"
PAYLOAD = "商品编号,商品名称,类别,售价,描述\n0007,合成咖啡杯,合成日用,69.00,合成说明\n0008,合成收纳盒,合成日用,89.00,\n".encode()


class NoDispatch:
    def dispatch(self, task_id):
        pass


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.incoming = self.root / "incoming"
        self.incoming.mkdir()
        url = f"sqlite:///{self.root / 'test.sqlite3'}"
        config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
        config.set_main_option(
            "script_location", str(Path(__file__).resolve().parents[1] / "migrations")
        )
        config.set_main_option("sqlalchemy.url", url)
        command.upgrade(config, "head")
        self.engine = create_engine(url)
        self.service = CatalogService(self.engine)
        self.admission = ImportAdmissionService(self.engine, NoDispatch())
        self.now = datetime.now(UTC)
        with self.engine.begin() as c:
            c.execute(
                app_user.insert().values(
                    user_id=OWNER,
                    login_name="synthetic.owner",
                    password_hash="synthetic",
                    account_state="active",
                    failed_login_count=0,
                    created_at=self.now,
                )
            )

    def tearDown(self):
        self.engine.dispose()
        self.temp.cleanup()

    def product(self, identifier="M001", price="12.00"):
        return {
            "product_id": identifier,
            "name": "合成手工商品",
            "price": price,
            "category_name": "合成类别",
            "status": "在售",
            "description": "合成说明",
            "source_system": DEFAULT_CATALOG_SOURCE,
        }

    def stage(self, body, kind="PRODUCT_MASTER"):
        key = f"incoming/{uuid4()}.csv"
        (self.root / key).write_bytes(body)
        return StagedImportFile(kind, hashlib.sha256(body).hexdigest(), key, len(body))

    def submit(self, body=PAYLOAD, preview=None):
        preview = preview or self.service.preview(body, DEFAULT_CATALOG_SOURCE, OWNER)
        return self.admission.admit(
            submitted_by_user_id=OWNER,
            submission=ImportSubmission(
                source_system=DEFAULT_CATALOG_SOURCE,
                source_export_id=preview["source_export_id"],
                schema_version=PRODUCT_CATALOG_SCHEMA,
                authorization_scope_ref="public-synthetic",
                catalog_preview_id=preview["preview_id"],
            ),
            staged_files=[self.stage(body)],
        )

    def test_manual_create_edit_and_duplicate(self):
        key = self.service.save(self.product(), OWNER, idempotency_key="one")
        p = self.service.get(key)
        self.assertIsNone(p["stock"])
        self.assertIsNone(p["sales"])
        self.assertEqual(p["row_version"], 1)
        self.assertEqual(key, self.service.save(self.product(), OWNER, idempotency_key="one"))
        with self.assertRaises(CatalogError):
            self.service.save(self.product(), OWNER)
        edit = {
            k: p[k]
            for k in [
                "name",
                "price",
                "category_name",
                "status",
                "department_name",
                "description",
                "row_version",
            ]
        }
        edit["price"] = "15.00"
        self.service.save(edit, OWNER, key=key)
        self.assertEqual(self.service.get(key)["price"], 15)
        with self.assertRaises(CatalogError):
            self.service.save(edit, OWNER, key=key)

    def test_full_csv_validation_and_private_columns(self):
        p = self.service.preview(
            "商品编号,商品名称,售价\nA,,5\nA,合成,-1\nB,合成,NaN\n".encode(),
            DEFAULT_CATALOG_SOURCE,
            OWNER,
        )
        self.assertFalse(p["valid"])
        self.assertEqual(p["counts"]["errors"], 4)
        self.assertIsNone(p["preview_id"])
        for body in [
            b"product_id,product_name,listed_price,phone\nA,x,1,1",
            b"product_id,product_id,listed_price\nA,A,1",
        ]:
            with self.assertRaises(CatalogError):
                parse_catalog_csv(body)

    def test_worker_publishes_and_refresh_keeps_same_data(self):
        task = self.submit()
        self.assertEqual(self.service.list(), [])
        result = IngestionWorker(self.engine, self.root).run(task.task_id)
        self.assertEqual(result.state, "completed")
        rows = self.service.list()
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["product_id"] for r in rows}, {"0007", "0008"})
        self.assertEqual(self.service.get("0007")["description"], "合成说明")
        self.assertEqual(CatalogService(self.engine).get("0007")["price"], 69)
        self.assertEqual(len(self.service.list(batch_id=task.batch_id)), 2)
        records = self.service.imports(task.task_id)
        self.assertEqual(records[0]["state"], "completed")
        self.assertEqual(records[0]["counts"]["created"], 2)

    def test_repeated_file_reuses_task_and_does_not_duplicate(self):
        first = self.submit()
        IngestionWorker(self.engine, self.root).run(first.task_id)
        second = self.submit()
        self.assertTrue(second.reused)
        self.assertEqual(first.task_id, second.task_id)
        self.assertEqual(len(self.service.list()), 2)

    def test_same_file_can_update_after_an_explicit_manual_edit(self):
        first = self.submit()
        IngestionWorker(self.engine, self.root).run(first.task_id)
        current = self.service.get("0007")
        edit = {
            key: current[key]
            for key in [
                "name",
                "price",
                "category_name",
                "status",
                "department_name",
                "description",
                "row_version",
            ]
        }
        edit["price"] = "99.00"
        self.service.save(edit, OWNER, key=current["product_key"])
        second = self.submit()
        self.assertFalse(second.reused)
        self.assertNotEqual(first.task_id, second.task_id)
        self.assertEqual(
            IngestionWorker(self.engine, self.root).run(second.task_id).state, "completed"
        )
        self.assertEqual(self.service.get("0007")["price"], 69)

    def test_preview_binds_contents_and_source(self):
        preview = self.service.preview(PAYLOAD, DEFAULT_CATALOG_SOURCE, OWNER)
        with self.assertRaises(CatalogError):
            self.submit(PAYLOAD.replace(b"69.00", b"79.00"), preview)
        with self.engine.connect() as c:
            self.assertEqual(c.execute(select(import_batch)).all(), [])

    def test_expired_or_other_actor_preview_is_rejected(self):
        preview = self.service.preview(PAYLOAD, DEFAULT_CATALOG_SOURCE, OWNER)
        with self.engine.begin() as c:
            c.execute(update(catalog_preview).values(expires_at=self.now - timedelta(minutes=1)))
        with self.assertRaises(CatalogError):
            self.submit(preview=preview)
        preview = self.service.preview(PAYLOAD, DEFAULT_CATALOG_SOURCE, OWNER)
        with self.engine.begin() as c:
            c.execute(
                update(catalog_preview)
                .where(catalog_preview.c.preview_id == preview["preview_id"])
                .values(actor_user_id="00000000-0000-4000-8000-000000000002")
            )
        with self.assertRaises(CatalogError):
            self.submit(preview=preview)

    def test_edit_after_preview_blocks_admission(self):
        preview = self.service.preview(PAYLOAD, DEFAULT_CATALOG_SOURCE, OWNER)
        self.service.save(self.product(), OWNER)
        with self.assertRaises(CatalogError):
            self.submit(preview=preview)

    def test_edit_after_admission_blocks_atomic_publication(self):
        task = self.submit()
        self.service.save(self.product(), OWNER)
        result = IngestionWorker(self.engine, self.root).run(task.task_id)
        self.assertEqual(result.state, "failed")
        self.assertEqual(len(self.service.list()), 1)
        with self.engine.connect() as c:
            self.assertEqual(
                c.execute(select(import_task.c.failure_code)).scalar_one(),
                "CATALOG_CONFLICT_REQUIRES_PREVIEW",
            )
            self.assertEqual(
                c.execute(select(data_version.c.visibility_state)).scalar_one(), "candidate"
            )

    def test_missing_optional_fields_do_not_erase_existing_description(self):
        key = self.service.save(self.product("0007", "69"), OWNER)
        body = "商品编号,商品名称,售价\n0007,合成更新,79\n".encode()
        task = self.submit(body)
        IngestionWorker(self.engine, self.root).run(task.task_id)
        row = self.service.get(key)
        self.assertEqual(row["description"], "合成说明")
        self.assertEqual(row["category_name"], "合成类别")
        self.assertEqual(row["price"], 79)

    def test_tampered_staged_file_never_reaches_catalogue(self):
        task = self.submit()
        for path in self.incoming.iterdir():
            path.write_bytes(b"tampered")
        self.assertEqual(IngestionWorker(self.engine, self.root).run(task.task_id).state, "failed")
        self.assertEqual(self.service.list(), [])

    def test_product_import_has_independent_sales_version(self):
        product_file = b"product_id,product_name,category_name,listed_price,product_status,department_name\nS1,synthetic,c,60,active,d\n"
        order_file = b"order_detail_id,order_id,ordered_at,product_id,item_quantity,original_unit_price,gross_sales_amount,discount_amount,recorded_sales_amount,recorded_profit_amount,order_status\nL1,O1,2026-01-14T10:00:00+08:00,S1,2,60,120,0,120,20,\xe5\xb7\xb2\xe5\xae\x8c\xe6\x88\x90\n"
        task = self.admission.admit(
            submitted_by_user_id=OWNER,
            submission=ImportSubmission(
                source_system=DEFAULT_CATALOG_SOURCE,
                source_export_id="sales",
                schema_version="qa-core-public-example-v1",
                authorization_scope_ref="public-synthetic",
            ),
            staged_files=[self.stage(product_file), self.stage(order_file, "ORDER_DETAIL")],
        )
        self.assertEqual(
            IngestionWorker(self.engine, self.root).run(task.task_id).state, "completed"
        )
        self.assertEqual(self.service.get("S1")["sales"], 2)
        import_task_result = self.submit(
            b"product_id,product_name,listed_price\nS1,synthetic updated,80\n"
        )
        self.assertEqual(
            IngestionWorker(self.engine, self.root).run(import_task_result.task_id).state,
            "completed",
        )
        self.assertEqual(self.service.get("S1")["sales"], 2)
        self.assertEqual(self.service.get("S1")["price"], 80)
        with self.engine.connect() as c:
            sources = set(
                c.execute(
                    select(data_version.c.source_system).where(
                        data_version.c.visibility_state == "published",
                        data_version.c.retired_at.is_(None),
                    )
                ).scalars()
            )
            self.assertEqual(
                sources, {DEFAULT_CATALOG_SOURCE, catalog_version_source(DEFAULT_CATALOG_SOURCE)}
            )

    def test_inventory_snapshot_is_preserved_by_catalogue_updates(self):
        key = self.service.save(self.product("0007"), OWNER)
        body = b"snapshot_at,product_id,available_stock,locked_stock,in_transit_stock\n2026-01-14T10:00:00,0007,8,1,2\n"
        from datetime import date

        task = self.admission.admit(
            submitted_by_user_id=OWNER,
            submission=ImportSubmission(
                source_system="manual_inventory_csv",
                source_export_id="inventory",
                schema_version="qa-core-inventory-snapshot-v1",
                authorization_scope_ref="public-synthetic",
                batch_type="DAILY_PARTITION_SNAPSHOT",
                business_date_start=date(2026, 1, 14),
                business_date_end=date(2026, 1, 14),
            ),
            staged_files=[self.stage(body, "INVENTORY_SNAPSHOT")],
        )
        self.assertEqual(
            IngestionWorker(self.engine, self.root).run(task.task_id).state, "completed"
        )
        self.assertEqual(self.service.get(key)["stock"], 8)
        catalogue = self.submit(PAYLOAD)
        self.assertEqual(
            IngestionWorker(self.engine, self.root).run(catalogue.task_id).state, "completed"
        )
        self.assertEqual(self.service.get(key)["stock"], 8)
