"""外部演示同步复用实际 Worker；未授权平台、身份和手工覆盖边界。"""

import unittest
from unittest.mock import patch
from uuid import UUID

from app.catalog_csv import CatalogError
from app.external_connections import ExternalConnections
from app.external_providers import DEMO_CONNECTOR_KEY
from app.import_admission import PrivateImportStorage
from app.ingestion_worker import IngestionWorker
from tests.test_catalog import OWNER, CatalogTests


class ExternalTests(unittest.IsolatedAsyncioTestCase):
    setUp = CatalogTests.setUp
    tearDown = CatalogTests.tearDown

    def external(self):
        return ExternalConnections(self.admission, PrivateImportStorage(self.root))

    def payload(self, real=False):
        return {
            "connector_key": "feishu_bitable" if real else DEMO_CONNECTOR_KEY,
            "connection_name": "合成连接",
            "upload_profile_key": "product_catalog",
            "sync_mode": "api_poll",
            "authorization_method": "oauth2" if real else "public_fixture",
            "resource_reference": "table-id" if real else "catalog-v1",
            "authorization_scope_ref": "public-synthetic",
            "schedule_key": "manual",
        }

    def connect(self):
        return self.external().create(self.payload(), OWNER)["connection_id"]

    async def test_test_connection_does_not_write_products(self):
        identifier = self.connect()
        result = self.external().test(identifier, OWNER)
        self.assertTrue(result["connected"])
        self.assertEqual(result["product_count"], 2)
        self.assertEqual(self.service.list(), [])

    async def test_sync_requires_test_and_actual_worker_publishes(self):
        identifier = self.connect()
        ext = self.external()
        with self.assertRaises(CatalogError):
            await ext.sync(identifier, OWNER)
        ext.test(identifier, OWNER)
        admitted = await ext.sync(identifier, OWNER)
        self.assertEqual(self.service.list(), [])
        self.assertEqual(
            IngestionWorker(self.engine, self.root).run(admitted["task_id"]).state, "completed"
        )
        rows = self.service.list()
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row["origin"] == "external" for row in rows))
        state = ext.list(OWNER)[0]
        self.assertEqual(state["state"], "connected")
        self.assertIsNotNone(state["last_success_at"])
        self.assertEqual(ext.history(identifier, OWNER)[0]["task_state"], "completed")

    async def test_second_sync_reuses_then_new_remote_version_updates(self):
        identifier = self.connect()
        ext = self.external()
        ext.test(identifier, OWNER)
        first = await ext.sync(identifier, OWNER)
        IngestionWorker(self.engine, self.root).run(first["task_id"])
        same = await ext.sync(identifier, OWNER)
        self.assertTrue(same["reused"])
        self.assertEqual(first["task_id"], same["task_id"])
        ext.list(OWNER)
        ext.set_demo_version(identifier, OWNER, "catalog-v2")
        ext.test(identifier, OWNER)
        newer = await ext.sync(identifier, OWNER)
        self.assertFalse(newer["reused"])
        IngestionWorker(self.engine, self.root).run(newer["task_id"])
        self.assertEqual(len(self.service.list()), 3)
        self.assertEqual(self.service.get("EXT-0001")["price"], 299)

    async def test_pending_task_cannot_be_started_twice(self):
        identifier = self.connect()
        ext = self.external()
        ext.test(identifier, OWNER)
        await ext.sync(identifier, OWNER)
        with self.assertRaises(CatalogError):
            await ext.sync(identifier, OWNER)

    async def test_real_platform_never_falls_back_to_demo(self):
        ext = self.external()
        identifier = ext.create(self.payload(True), OWNER)["connection_id"]
        with self.assertRaises(CatalogError) as failure:
            ext.test(identifier, OWNER)
        self.assertEqual(failure.exception.status, 503)
        self.assertEqual(self.service.list(), [])
        with self.assertRaises(CatalogError):
            await ext.sync(identifier, OWNER)

    async def test_completed_task_does_not_overwrite_later_connection_test(self):
        identifier = self.connect()
        ext = self.external()
        ext.test(identifier, OWNER)
        task = await ext.sync(identifier, OWNER)
        IngestionWorker(self.engine, self.root).run(task["task_id"])
        ext.list(OWNER)
        ext.set_demo_version(identifier, OWNER, "catalog-v2")
        row = ext.list(OWNER)[0]
        self.assertEqual(row["state"], "configured")
        self.assertIsNone(row["tested_at"])
        with patch(
            "app.external_connections.provider_for", side_effect=CatalogError("受控连接错误", 503)
        ):
            with self.assertRaises(CatalogError):
                ext.test(identifier, OWNER)
        self.assertEqual(ext.list(OWNER)[0]["state"], "error")

    async def test_admitted_task_keeps_staged_file_if_connection_state_save_fails(self):
        identifier = self.connect()
        ext = self.external()
        ext.test(identifier, OWNER)
        with patch.object(ext, "_save_admission", side_effect=RuntimeError("synthetic")):
            with self.assertRaises(CatalogError):
                await ext.sync(identifier, OWNER)
        task_id = ext.list(OWNER)[0]["last_task_id"]
        self.assertIsNotNone(task_id)
        self.assertEqual(IngestionWorker(self.engine, self.root).run(task_id).state, "completed")
        self.assertEqual(len(self.service.list()), 2)

    async def test_http_unconfigured_platform_returns_controlled_error(self):
        import json

        from app.main import external_connection_test
        from starlette.requests import Request

        ext = self.external()
        identifier = ext.create(self.payload(True), OWNER)["connection_id"]
        request = Request(
            {
                "type": "http",
                "method": "POST",
                "path": "/api/v1/external/connections",
                "headers": [],
            }
        )
        request.state.user_id = OWNER
        with (
            patch("app.main._external_connections", return_value=ext),
            patch("app.main.require_csrf"),
        ):
            response = external_connection_test(UUID(identifier), request)
        self.assertEqual(response.status_code, 503)
        self.assertIn("适配器与授权尚未配置", json.loads(response.body)["detail"])
        self.assertEqual(ext.list(OWNER)[0]["state"], "error")

    async def test_owner_scope_and_readonly_remote_products(self):
        identifier = self.connect()
        ext = self.external()
        with self.assertRaises(CatalogError):
            ext.test(identifier, "00000000-0000-4000-8000-000000000002")
        ext.test(identifier, OWNER)
        result = await ext.sync(identifier, OWNER)
        IngestionWorker(self.engine, self.root).run(result["task_id"])
        current = self.service.get("EXT-0001")
        edit = {
            key: current[key]
            for key in (
                "name",
                "price",
                "category_name",
                "status",
                "department_name",
                "description",
                "row_version",
            )
        }
        with self.assertRaises(CatalogError):
            self.service.save(edit, OWNER, key=current["product_key"])
        with self.assertRaises(CatalogError):
            self.service.save(
                {
                    "product_id": "X",
                    "name": "synthetic",
                    "price": 1,
                    "source_system": current["source_system"],
                },
                OWNER,
            )

    async def test_manual_upload_mode_not_available_in_external_module(self):
        payload = self.payload()
        payload["sync_mode"] = "manual_export_csv"
        with self.assertRaises(CatalogError):
            self.external().create(payload, OWNER)
        self.assertTrue(
            all(
                mode["key"] != "manual_export_csv"
                for row in self.external().capabilities()["connectors"]
                for mode in row["sync_modes"]
            )
        )
