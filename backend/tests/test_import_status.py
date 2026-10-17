# =============================================================================
# QA Core 模块说明：backend/tests/test_import_status.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import asyncio
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import httpx
from app.auth_bootstrap import app_user, metadata
from app.auth_service import SESSION_COOKIE_NAME
from app.import_models import (
    import_batch,
    import_failure_report,
    import_task,
    import_task_checkpoint,
)
from app.import_status import ImportStatusService
from app.main import app
from app.web_security import CSRF_COOKIE_NAME, CSRF_HEADER_NAME
from sqlalchemy import create_engine

OWNER_ID = "00000000-0000-4000-8000-000000000001"
OTHER_USER_ID = "00000000-0000-4000-8000-000000000099"
OWNER_TASK_ID = "00000000-0000-4000-8000-000000000010"
OTHER_TASK_ID = "00000000-0000-4000-8000-000000000011"
OWNER_BATCH_ID = "00000000-0000-4000-8000-000000000020"
OTHER_BATCH_ID = "00000000-0000-4000-8000-000000000021"
NOW = datetime(2026, 8, 24, 9, 30, tzinfo=UTC)


class StatusAuthService:
    def account_identity(self, user_id):
        return {"login_name": "status.owner", "role": "admin"}

    def authenticated_user(self, token: str) -> str:
        if token != "synthetic-status-token":
            from app.auth_service import AuthenticationError

            raise AuthenticationError("synthetic invalid token")
        return OWNER_ID


class ImportStatusTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.engine = create_engine(f"sqlite:///{Path(self.temp_dir.name) / 'status.sqlite3'}")
        metadata.create_all(self.engine)
        self._seed()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _seed(self) -> None:
        with self.engine.begin() as connection:
            for user_id, login_name in (
                (OWNER_ID, "status.owner"),
                (OTHER_USER_ID, "status.other"),
            ):
                connection.execute(
                    app_user.insert().values(
                        user_id=user_id,
                        login_name=login_name,
                        password_hash="synthetic-hash",
                        account_state="active",
                        failed_login_count=0,
                        locked_until=None,
                        created_at=NOW,
                        disabled_at=None,
                    )
                )
            for batch_id, user_id, export_id in (
                (OWNER_BATCH_ID, OWNER_ID, "status-owner"),
                (OTHER_BATCH_ID, OTHER_USER_ID, "status-other"),
            ):
                connection.execute(
                    import_batch.insert().values(
                        batch_id=batch_id,
                        submitted_by_user_id=user_id,
                        batch_type="HISTORICAL_FULL",
                        source_system="synthetic-status",
                        source_export_id=export_id,
                        schema_version="synthetic-v1",
                        idempotency_key=f"key-{export_id}",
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
                        authorization_scope_ref="synthetic-only",
                        created_at=NOW,
                        updated_at=NOW,
                    )
                )
            connection.execute(
                import_task.insert().values(
                    task_id=OWNER_TASK_ID,
                    batch_id=OWNER_BATCH_ID,
                    attempt_no=1,
                    recovered_from_task_id=None,
                    manifest_fingerprint="a" * 64,
                    task_type="INGEST_AND_PUBLISH",
                    state="failed",
                    created_at=NOW,
                    state_changed_at=NOW,
                    claimed_at=NOW,
                    finished_at=NOW,
                    failed_from_state="validating",
                    failure_code="SYNTHETIC_SAFE_FAILURE",
                    created_by_user_id=OWNER_ID,
                )
            )
            connection.execute(
                import_task.insert().values(
                    task_id=OTHER_TASK_ID,
                    batch_id=OTHER_BATCH_ID,
                    attempt_no=1,
                    recovered_from_task_id=None,
                    manifest_fingerprint="b" * 64,
                    task_type="INGEST_AND_PUBLISH",
                    state="pending",
                    created_at=NOW,
                    state_changed_at=NOW,
                    claimed_at=None,
                    finished_at=None,
                    failed_from_state=None,
                    failure_code=None,
                    created_by_user_id=OTHER_USER_ID,
                )
            )
            connection.execute(
                import_task_checkpoint.insert(),
                [
                    {
                        "checkpoint_id": "00000000-0000-4000-8000-000000000030",
                        "task_id": OWNER_TASK_ID,
                        "checkpoint_key": "MANIFEST_LOCKED",
                        "sequence_no": 10,
                        "input_fingerprint": "a" * 64,
                        "handler_version": "synthetic",
                        "summary_json": {"file_count": 1},
                        "completed_at": NOW,
                    },
                    {
                        "checkpoint_id": "00000000-0000-4000-8000-000000000031",
                        "task_id": OWNER_TASK_ID,
                        "checkpoint_key": "INPUTS_VERIFIED",
                        "sequence_no": 20,
                        "input_fingerprint": "a" * 64,
                        "handler_version": "synthetic",
                        "summary_json": {"file_count": 1},
                        "completed_at": NOW,
                    },
                ],
            )
            connection.execute(
                import_failure_report.insert().values(
                    failure_report_id="00000000-0000-4000-8000-000000000040",
                    task_id=OWNER_TASK_ID,
                    failure_code="SYNTHETIC_SAFE_FAILURE",
                    error_category="data_format",
                    user_message="公开合成测试中的安全失败提示。",
                    recommended_action="修正模板后重新提交。",
                    created_at=NOW,
                )
            )

    def test_status_is_scoped_and_only_exposes_controlled_progress(self) -> None:
        statuses = ImportStatusService(self.engine).list_for_user(OWNER_ID)

        self.assertEqual(len(statuses), 1)
        status = statuses[0]
        self.assertEqual(status.task_id, OWNER_TASK_ID)
        self.assertEqual(status.completed_step_count, 2)
        self.assertEqual(status.total_step_count, 9)
        self.assertEqual(status.latest_completed_step.label, "导入文件已核验")
        self.assertEqual(status.failed_step, "校验导入文件")
        self.assertEqual(status.failure_message, "公开合成测试中的安全失败提示。")
        self.assertEqual(status.recommended_action, "修正模板后重新提交。")
        self.assertNotIn("SYNTHETIC_SAFE_FAILURE", str(status))

        other_statuses = ImportStatusService(self.engine).list_for_user(OTHER_USER_ID)
        self.assertEqual([item.task_id for item in other_statuses], [OTHER_TASK_ID])
        self.assertNotIn(OWNER_TASK_ID, str(other_statuses))

    def test_api_requires_login_and_returns_only_the_authenticated_users_tasks(self) -> None:
        class Admission:
            engine = self.engine

        async def request(token: str | None = None) -> httpx.Response:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                if token is not None:
                    client.cookies.set(SESSION_COOKIE_NAME, token)
                return await client.get("/api/v1/imports/tasks")

        with (
            patch("app.main.import_admission", (Admission(), object())),
            patch("app.main.auth_service", StatusAuthService()),
        ):
            unauthorized = asyncio.run(request())
            response = asyncio.run(request("synthetic-status-token"))

        self.assertEqual(unauthorized.status_code, 401)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual([item["task_id"] for item in body], [OWNER_TASK_ID])
        self.assertEqual(body[0]["completed_step_count"], 2)
        self.assertEqual(body[0]["failed_step"], "校验导入文件")
        self.assertNotIn("SYNTHETIC_SAFE_FAILURE", response.text)

    def test_preview_api_requires_authenticated_csrf_and_returns_no_source_header_values(
        self,
    ) -> None:
        async def request(*, authenticated: bool, csrf: bool) -> httpx.Response:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                if authenticated:
                    client.cookies.set(SESSION_COOKIE_NAME, "synthetic-status-token")
                if csrf:
                    client.cookies.set(CSRF_COOKIE_NAME, "synthetic-csrf-token")
                return await client.post(
                    "/api/v1/imports/preview",
                    headers={CSRF_HEADER_NAME: "synthetic-csrf-token"} if csrf else {},
                    data={
                        "entity_kinds": ["PRODUCT_MASTER", "ORDER_DETAIL"],
                        "schema_version": "qa-core-public-example-v1",
                    },
                    files=[
                        (
                            "files",
                            (
                                "products.csv",
                                b"product_id,product_name,category_name,listed_price,product_status,department_name\nP1,synthetic,category,1,\xe5\x9c\xa8\xe5\x94\xae,dept\n",
                                "text/csv",
                            ),
                        ),
                        (
                            "files",
                            (
                                "orders.csv",
                                b"order_detail_id,order_id,ordered_at,product_id,item_quantity,original_unit_price,gross_sales_amount,discount_amount,recorded_sales_amount,recorded_profit_amount,order_status\nD1,O1,2026-01-01 00:00,P1,1,1,1,0,1,1,\xe5\xb7\xb2\xe5\xae\x8c\xe6\x88\x90\n",
                                "text/csv",
                            ),
                        ),
                    ],
                )

        class Admission:
            engine = self.engine

        with (
            patch("app.main.import_admission", (Admission(), object())),
            patch("app.main.auth_service", StatusAuthService()),
        ):
            unauthorized = asyncio.run(request(authenticated=False, csrf=False))
            csrf_denied = asyncio.run(request(authenticated=True, csrf=False))
            response = asyncio.run(request(authenticated=True, csrf=True))

        self.assertEqual(unauthorized.status_code, 401)
        self.assertEqual(csrf_denied.status_code, 403)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["valid"])
        self.assertTrue(body["dry_run"])
        self.assertNotIn("synthetic", response.text)
        self.assertNotIn("product_id", response.text)


if __name__ == "__main__":
    unittest.main()
