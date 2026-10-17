"""公开合成创作 API、事务、任务恢复、媒体权限与金额边界。"""

import copy
import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from alembic import command
from alembic.config import Config
from app.creative_api import install_creative_api
from app.creative_contract import CreativeError, diagnose, validate_workflow
from app.creative_providers import download_output, model_status
from app.creative_service import CreativeService
from app.creative_worker import CreativeWorker
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine


def png(color="blue"):
    stream = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(stream, format="PNG")
    return stream.getvalue()


class CreativeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(
            "os.environ",
            {
                "QA_CORE_TESTING": "true",
                "QA_CORE_CREATIVE_DEMO_ENABLED": "true",
                "QA_CORE_CREATIVE_EXTERNAL_ENABLED": "false",
                "QA_CORE_CREATIVE_MATERIAL_SEARCH_ENABLED": "false",
            },
        )
        self.env.start()
        url = f"sqlite:///{self.temp.name}/test.sqlite3"
        cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
        cfg.set_main_option(
            "script_location", str(Path(__file__).resolve().parents[1] / "migrations")
        )
        cfg.set_main_option("sqlalchemy.url", url)
        command.upgrade(cfg, "head")
        self.engine = create_engine(url, connect_args={"check_same_thread": False})
        self.service = CreativeService(self.engine)

    def tearDown(self):
        self.engine.dispose()
        self.env.stop()
        self.temp.cleanup()

    def values(self, **kwargs):
        return dict(
            product_id="demo-bottle",
            product_name="合成商品",
            facts="公开合成说明",
            style="简约",
            background="白底",
            motion="推进",
            duration=8,
            ratio="1:1",
            asset_ids=[],
            budget=10,
            confirmed_facts=True,
            mode="image",
            template_id="template-white",
            provider="demo",
            client_request_id=str(uuid4()),
            **kwargs,
        )

    def complete_to_review(self, worker, key):
        deadline = time.time() + 10
        while time.time() < deadline:
            worker.tick()
            row = next(r for r in self.service.runs() if r["id"] == key)
            if row["state"] in ("waiting_confirmation", "failed", "completed"):
                return row
            time.sleep(0.03)
        self.fail("任务超过等待时间")

    def test_all_seed_workflows_valid(self):
        for flow in self.service.snapshot()["workflows"]:
            validate_workflow(flow)

    def test_production_no_business_demo(self):
        with patch.dict("os.environ", {"QA_CORE_CREATIVE_DEMO_ENABLED": "false"}):
            # 新建独立空库验证首次初始化，不能拿已种子的测试库冒充正式库。
            with self.engine.begin() as c:
                from app.creative_models import creative_workspace

                c.execute(creative_workspace.delete())
            service = CreativeService(self.engine)
            self.assertEqual(service.snapshot()["assets"], [])
            self.assertEqual(service.ads()["rows"], [])
            with self.assertRaises(CreativeError):
                service.start_run("flow-image", self.values(), "owner")

    def test_persistence_second_service(self):
        self.service.category("合成分类")
        self.assertIn("合成分类", CreativeService(self.engine).snapshot()["categories"])

    def test_parallel_mutations_do_not_drop_or_fail(self):
        from concurrent.futures import ThreadPoolExecutor

        names = [f"公开合成并发分类{i}" for i in range(32)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(self.service.category, names))
        stored = self.service.snapshot()["categories"]
        self.assertTrue(all(name in stored for name in names))

    def test_upload_actual_decode_and_duplicate(self):
        rows = self.service.upload([("test.png", "image/png", png())], {"rights": "合成自制图片"})
        self.assertEqual(self.service.content(rows[0]["id"])[0], png())
        with self.assertRaises(CreativeError):
            self.service.upload([("another.png", "image/png", png())], {"rights": "自制"})
        with self.assertRaises(CreativeError):
            self.service.upload([("fake.png", "image/png", b"not an image")], {"rights": "自制"})

    def test_atomic_upload_failure(self):
        before = len(self.service.snapshot()["assets"])
        with self.assertRaises(CreativeError):
            self.service.upload(
                [("ok.png", "image/png", png()), ("bad.png", "image/png", b"bad")],
                {"rights": "自制"},
            )
        self.assertEqual(len(self.service.snapshot()["assets"]), before)

    def test_delete_archived_only_and_free_content(self):
        row = self.service.upload([("test.png", "image/png", png())], {"rights": "自制"})[0]
        with self.assertRaises(CreativeError):
            self.service.delete_asset(row["id"])
        self.service.archive_asset(row["id"], True)
        self.service.delete_asset(row["id"])
        with self.assertRaises(CreativeError):
            self.service.content(row["id"])

    def test_template_history_and_stale_version(self):
        row = self.service.save_definition(
            "template", dict(name="合成模板", body="{{product}} {{facts}}", mode="image"), {}
        )
        old = copy.deepcopy(row)
        row["body"] = "{{product}}"
        self.service.save_definition("template", row, {})
        self.assertEqual(
            [r["version"] for r in self.service.definitions("template", row["id"])], [2, 1]
        )
        with self.assertRaises(CreativeError):
            self.service.save_definition("template", old, {})

    def test_duplicate_flow_publish_archive(self):
        flow = self.service.snapshot()["workflows"][0]
        with self.assertRaises(CreativeError):
            self.service.save_definition("workflow", flow, {"publish": True})
        copied = self.service.save_definition(
            "workflow", flow, {"duplicate": True, "publish": True}
        )
        self.service.archive_definition("workflow", copied["id"])
        with self.assertRaises(CreativeError):
            self.service.start_run(copied["id"], self.values(), "owner")

    def test_delete_user_workflow_preserves_history_and_running_snapshot(self):
        flow = self.service.snapshot()["workflows"][0]
        copied = self.service.save_definition(
            "workflow", flow, {"duplicate": True, "publish": True}
        )
        run = self.service.start_run(copied["id"], self.values(), "owner")
        self.assertTrue(self.service.delete_workflow(copied["id"])["deleted"])
        self.assertNotIn(copied["id"], [w["id"] for w in self.service.snapshot()["workflows"]])
        self.assertTrue(self.service.definitions("workflow", copied["id"]))
        saved = next(r for r in self.service.runs("owner") if r["id"] == run["id"])
        self.assertEqual(saved["workflow"]["id"], copied["id"])
        with self.assertRaises(CreativeError):
            self.service.start_run(copied["id"], self.values(), "owner")
        with self.assertRaises(CreativeError):
            self.service.delete_workflow(copied["id"])

    def test_delete_builtin_workflow_rejected(self):
        with self.assertRaises(CreativeError):
            self.service.delete_workflow("flow-image")
        self.assertIn("flow-image", [w["id"] for w in self.service.snapshot()["workflows"]])

    def test_delete_workflow_api_auth_csrf_and_builtin_boundary(self):
        app = FastAPI()
        install_creative_api(app, lambda: self.engine)

        @app.middleware("http")
        async def authentication(request, call_next):
            if request.headers.get("x-public-test-auth"):
                request.state.user_id = "owner"
            return await call_next(request)

        client = TestClient(app)
        flow = self.service.snapshot()["workflows"][0]
        copied = self.service.save_definition("workflow", flow, {"duplicate": True})
        url = f"/api/v1/creative/workflow-definitions/{copied['id']}"
        self.assertEqual(client.delete(url).status_code, 401)
        headers = {"x-public-test-auth": "true"}
        self.assertEqual(client.delete(url, headers=headers).status_code, 403)
        client.cookies.set("qa_core_csrf", "public-token")
        headers["x-csrf-token"] = "public-token"
        self.assertEqual(
            client.delete(
                "/api/v1/creative/workflow-definitions/flow-image", headers=headers
            ).status_code,
            400,
        )
        self.assertEqual(client.delete(url, headers=headers).status_code, 200)
        self.assertEqual(client.delete(url, headers=headers).status_code, 404)

    def test_cycle_review_and_unknown_nodes_reject(self):
        flow = self.service.snapshot()["workflows"][0]
        flow["edges"].append(dict(id="bad", source="n4", target="n1"))
        with self.assertRaises(CreativeError):
            validate_workflow(flow)
        flow = self.service.snapshot()["workflows"][0]
        flow["nodes"][3]["data"]["kind"] = "image"
        with self.assertRaises(CreativeError):
            validate_workflow(flow)

    def test_run_idempotency_and_changed_body(self):
        values = self.values()
        first = self.service.start_run("flow-image", values, "owner")
        self.assertEqual(self.service.start_run("flow-image", values, "owner")["id"], first["id"])
        values["facts"] = "不同事实"
        with self.assertRaises(CreativeError):
            self.service.start_run("flow-image", values, "owner")

    def test_worker_progress_without_reads_and_review_save(self):
        run = self.service.start_run("flow-image", self.values(), "owner")
        worker = CreativeWorker(lambda: self.service)
        worker.start()
        try:
            time.sleep(2.5)
            row = next(r for r in self.service.runs() if r["id"] == run["id"])
            self.assertEqual(row["state"], "waiting_confirmation", row.get("error"))
            asset = next(
                a for a in self.service.snapshot()["assets"] if a.get("run_id") == run["id"]
            )
            self.assertEqual(asset["status"], "pending_review")
            self.service.action_run(run["id"], "approve")
            time.sleep(1)
            self.assertEqual(self.service.runs()[0]["state"], "completed")
            self.assertEqual(
                next(a for a in self.service.snapshot()["assets"] if a["id"] == asset["id"])[
                    "status"
                ],
                "ready",
            )
        finally:
            worker.stop()

    def test_cancel_never_saves(self):
        run = self.service.start_run("flow-image", self.values(), "owner")
        self.service.action_run(run["id"], "cancel")
        worker = CreativeWorker(lambda: self.service)
        worker.tick()
        worker.stop()
        self.assertEqual(self.service.runs()[0]["state"], "cancelled")
        self.assertEqual(self.service.runs()[0]["result_asset_ids"], [])

    def test_failure_persists(self):
        values = self.values()
        values["simulate_failure"] = True
        run = self.service.start_run("flow-image", values, "owner")
        worker = CreativeWorker(lambda: self.service)
        try:
            row = self.complete_to_review(worker, run["id"])
            self.assertEqual(row["state"], "failed")
        finally:
            worker.stop()

    def test_parallel_diagnosis_roles(self):
        values = self.values()
        values.update(mode="ads", campaign_ids=["campaign-live"])
        run = self.service.start_run("flow-live", values, "owner")
        worker = CreativeWorker(lambda: self.service)
        try:
            row = self.complete_to_review(worker, run["id"])
            self.assertEqual(row["state"], "waiting_confirmation")
            names = {
                a["name"] for s in row["steps"] for a in s.get("artifact", {}).get("agents", [])
            }
            self.assertEqual(len(names), 6)
        finally:
            worker.stop()

    def test_budget_stale_and_repeated_confirmation(self):
        first = self.service.preview_proposal("campaign-live", "1900")
        stale = self.service.preview_proposal("campaign-live", "2000")
        self.assertFalse(self.service.confirm_proposal(first["id"])["executed_on_platform"])
        self.service.confirm_proposal(first["id"])
        with self.assertRaises(CreativeError):
            self.service.confirm_proposal(stale["id"])

    def test_missing_cost_and_empty_denominators(self):
        self.assertIsNone(diagnose([])["metric"]["roas"])
        self.assertIsNone(diagnose([])["metric"]["contribution_cents"])
        self.assertTrue(self.service.ads()["metric"]["cost_missing"])

    def test_model_disabled_never_called(self):
        values = self.values()
        values["provider"] = "seedance"
        with patch("httpx.Client") as transport, self.assertRaises(CreativeError):
            self.service.start_run("flow-image", values, "owner")
        transport.assert_not_called()
        self.assertFalse(next(x for x in model_status(True) if x["id"] == "seedance")["configured"])

    def test_media_ssrf_rejected(self):
        for url in (
            "http://127.0.0.1/x",
            "https://evil.example/a",
            "https://aliyuncs.com.evil.example/a",
        ):
            with self.assertRaises(CreativeError):
                download_output(url, "image")

    def test_image_only_configuration_and_pinned_quote(self):
        settings = {
            "QA_CORE_CREATIVE_EXTERNAL_ENABLED": "true",
            "QA_CORE_CREATIVE_SEEDANCE_API_KEY": "public-synthetic-not-a-real-key",
            "QA_CORE_CREATIVE_SEEDANCE_IMAGE_MODEL": "public-image-model",
            "QA_CORE_CREATIVE_SEEDANCE_IMAGE_COST_CENTS": "75",
            "QA_CORE_CREATIVE_SEEDANCE_VIDEO_MODEL": "",
            "QA_CORE_CREATIVE_SEEDANCE_VIDEO_COST_CENTS": "",
        }
        values = self.values()
        values.update(provider="seedance", external_consent=True)
        with patch.dict("os.environ", settings), patch("httpx.Client") as transport:
            model = next(m for m in model_status(False) if m["id"] == "seedance")
            self.assertEqual(model["modes"], ["image"])
            row = self.service.start_run("flow-image", values, "owner")
            self.assertEqual(row["estimated_cost_cents"], 75)
            self.assertEqual(row["model_ids"]["image"], "public-image-model")
            transport.assert_not_called()

    def test_actual_local_slideshow(self):
        from app.creative_render import compose

        data = compose(
            [("image/png", png()), ("image/png", png("red"))], dict(duration=3, ratio="1:1")
        )
        self.assertGreater(len(data), 1000)
        self.assertEqual(data[4:8], b"ftyp")

    def test_overview_http_all_read_write_contracts(self):
        app = FastAPI()
        install_creative_api(app, lambda: self.engine)

        @app.middleware("http")
        async def authentication(request, call_next):
            request.state.user_id = "owner"
            return await call_next(request)

        client = TestClient(app)
        client.cookies.set("qa_core_csrf", "public-token")
        headers = {"x-csrf-token": "public-token"}
        self.assertEqual(
            client.get("/api/v1/overview?period=week").json()["metrics"][1]["value"], 11424
        )
        self.assertEqual(
            client.get("/api/v1/overview/orders?page=1&pageSize=6").json()["total"], 18
        )
        response = client.post(
            "/api/v1/overview/orders",
            json={
                "product": "公开合成商品",
                "customer": "合成客户",
                "channel": "合成渠道",
                "amount": 12.34,
                "quantity": 2,
                "status": "paid",
            },
            headers=headers,
        )
        self.assertEqual(response.status_code, 201)
        key = response.json()["id"]
        self.assertEqual(client.get(f"/api/v1/overview/orders/{key}").status_code, 200)
        body = response.json()
        body["amount"] = 22.22
        self.assertEqual(
            client.patch(f"/api/v1/overview/orders/{key}", json=body, headers=headers).json()[
                "amount"
            ],
            22.22,
        )
        self.assertEqual(
            client.put(
                "/api/v1/overview/budget", json={"planned": 120000}, headers=headers
            ).status_code,
            200,
        )
        self.assertEqual(
            client.post(
                "/api/v1/overview/insights", json={"period": "month"}, headers=headers
            ).status_code,
            200,
        )
        self.assertEqual(client.get("/api/v1/overview/notifications").status_code, 200)
        self.assertTrue(
            client.patch(
                "/api/v1/overview/notifications/n1", json={"read": True}, headers=headers
            ).json()["items"][0]["read"]
        )

    def test_actual_overview_empty_scope_and_read_only(self):
        from app.overview_service import OverviewService

        self.service.demo = False
        service = OverviewService(self.service)
        result = service.overview()
        self.assertEqual(result["metrics"][1]["value"], 0)
        self.assertIsNone(result["metrics"][2]["value"])
        self.assertEqual(result["data_versions"], [])
        with self.assertRaises(CreativeError):
            service.save_order({})
        self.service.demo = True
        with self.assertRaises(CreativeError):
            service.save_order(
                dict(
                    product="合成商品",
                    customer="合成客户",
                    channel="合成渠道",
                    amount="bad",
                    quantity=1,
                    status="paid",
                )
            )

    def test_import_reports_atomic_and_live_write_rejected(self):
        campaigns = [dict(id="own", name="合成推广", scene="commerce", budget_cents=100000)]
        rows = [
            dict(
                campaign_id="own",
                date="2026-10-01",
                spend_cents=10000,
                revenue_cents=20000,
                refund_cents=0,
                cost_cents=None,
                fees_cents=None,
                impressions=1000,
                clicks=10,
                orders=1,
                currency="CNY",
                timezone="Asia/Shanghai",
                attribution="公开合成点击归因",
            )
        ]
        self.service.import_reports({"campaigns": campaigns, "rows": rows})
        self.assertEqual(self.service.ads()["source"], "import")
        with self.assertRaises(CreativeError):
            self.service.preview_proposal("own", "1100")
        rows[0]["spend_cents"] = -1
        with self.assertRaises(CreativeError):
            self.service.import_reports({"campaigns": campaigns, "rows": rows})
        self.assertEqual(self.service.ads()["rows"][0]["spend_cents"], 10000)

    def test_connector_disabled_never_external_request(self):
        with patch("httpx.Client") as client, self.assertRaises(CreativeError):
            self.service.sync_reports()
        client.assert_not_called()

    def test_provider_wire_contracts_without_external_requests(self):
        from app.creative_providers import generate

        values = self.values()
        with patch(
            "app.creative_providers._json",
            return_value={
                "data": [{"url": "https://arkdocs.tos-cn-beijing.volces.com/public.png"}]
            },
        ) as transport:
            result = generate(
                "seedance",
                "image",
                values,
                "公开提示",
                [("image/png", png())],
                model_ids={"image": "public-pinned-model"},
            )
            self.assertEqual(result["kind"], "image")
            self.assertIn("image", transport.call_args.args[3])
            self.assertEqual(transport.call_args.args[3]["model"], "public-pinned-model")
        with patch("app.creative_providers._json", return_value={"id": "public-task"}):
            result = generate("seedance", "video", values, "公开提示", [("image/png", png())])
            self.assertTrue(result["pending"])
        with patch(
            "app.creative_providers._json",
            return_value={
                "status": "succeeded",
                "content": {"video_url": "https://public.volces.com/result.mp4"},
            },
        ):
            self.assertEqual(
                generate("seedance", "video", values, "公开提示", [], "public-task")["kind"],
                "video",
            )
        with patch(
            "app.creative_providers._json", return_value={"output": {"task_id": "public-task"}}
        ):
            self.assertTrue(generate("wan", "image", values, "公开提示", [])["pending"])

    def test_restart_pending_lease_recovered(self):
        run = self.service.start_run("flow-image", self.values(), "owner")
        claimed = CreativeWorker.claim(self.service)
        self.assertIsNotNone(claimed)

        def expire(state, _):
            state["runs"][0]["steps"][0]["lease_until"] = 0

        self.service.mutate(expire)
        worker = CreativeWorker(lambda: CreativeService(self.engine))
        try:
            row = self.complete_to_review(worker, run["id"])
            self.assertEqual(row["state"], "waiting_confirmation")
        finally:
            worker.stop()

    def test_authenticated_api_csrf_and_media_range(self):
        app = FastAPI()
        install_creative_api(app, lambda: self.engine)

        @app.middleware("http")
        async def authentication(request, call_next):
            if request.headers.get("x-public-test-auth"):
                request.state.user_id = "owner"
            return await call_next(request)

        client = TestClient(app)
        self.assertEqual(client.get("/api/v1/creative/workspace").status_code, 401)
        headers = {"x-public-test-auth": "true"}
        self.assertEqual(client.get("/api/v1/creative/workspace", headers=headers).status_code, 200)
        self.assertEqual(
            client.post(
                "/api/v1/creative/asset-categories", json={"name": "新分类"}, headers=headers
            ).status_code,
            403,
        )
        client.cookies.set("qa_core_csrf", "public-token")
        headers["x-csrf-token"] = "public-token"
        response = client.post(
            "/api/v1/creative/assets",
            files={"files": ("test.png", png(), "image/png")},
            data={"rights": "公开合成自制"},
            headers=headers,
        )
        self.assertEqual(response.status_code, 201, response.text)
        key = response.json()[0]["id"]
        url = f"/api/v1/creative/assets/{key}/content"
        self.assertEqual(client.get(url).status_code, 401)
        response = client.get(url, headers={**headers, "Range": "bytes=0-9"})
        self.assertEqual(response.status_code, 206)
        self.assertEqual(len(response.content), 10)
        self.assertEqual(
            client.get(url, headers={**headers, "Range": "bytes=999999-"}).status_code, 416
        )


if __name__ == "__main__":
    unittest.main()
