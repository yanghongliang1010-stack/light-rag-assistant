"""上线就绪必须覆盖导入 Worker、完整迁移及探针的 HTTP 状态。"""

import asyncio
import os
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
from app.auth_bootstrap import app_user, metadata
from app.main import app
from app.readiness import _pilot_database_component, readiness
from app.schemas import DependencyStatusResponse
from sqlalchemy import create_engine


def ready_component(name: str) -> DependencyStatusResponse:
    return DependencyStatusResponse(name=name, state="READY", required=True, reason="synthetic")


class LaunchReadinessTests(unittest.TestCase):
    def test_missing_or_stale_worker_blocks_pilot_readiness(self) -> None:
        for state in ("NOT_VERIFIED", "UNAVAILABLE"):
            with (
                self.subTest(state=state),
                patch.dict(os.environ, {"QA_CORE_ENV": "pilot"}, clear=True),
                patch(
                    "app.readiness._pilot_database_component",
                    return_value=ready_component("database"),
                ),
                patch(
                    "app.readiness._pilot_redis_component", return_value=ready_component("redis")
                ),
                patch(
                    "app.readiness.worker_heartbeat_age_seconds",
                    return_value=None if state == "NOT_VERIFIED" else 1000,
                ),
            ):
                result = readiness()
                self.assertEqual(result.status, "not_ready")
                self.assertTrue(result.components[2].required)

    def test_all_required_dependencies_ready_does_not_require_a_model_call(self) -> None:
        with (
            patch.dict(os.environ, {"QA_CORE_ENV": "pilot"}, clear=True),
            patch(
                "app.readiness._pilot_database_component", return_value=ready_component("database")
            ),
            patch("app.readiness._pilot_redis_component", return_value=ready_component("redis")),
            patch("app.readiness.worker_heartbeat_age_seconds", return_value=10),
            patch("app.readiness.get_mixed_model_settings", side_effect=RuntimeError("disabled")),
        ):
            result = readiness()
        self.assertEqual(result.status, "ready")
        self.assertFalse(result.components[3].required)

    def test_login_compatible_old_database_is_not_a_ready_application(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            url = f"sqlite:///{Path(directory) / 'synthetic.sqlite3'}"
            engine = create_engine(url)
            metadata.create_all(engine)
            with engine.begin() as connection:
                connection.exec_driver_sql("CREATE TABLE alembic_version(version_num VARCHAR(64))")
                connection.exec_driver_sql(
                    "INSERT INTO alembic_version VALUES ('0002_auth_sessions_lockout')"
                )
                connection.execute(
                    app_user.insert().values(
                        user_id=str(uuid4()),
                        login_name="synthetic.owner",
                        password_hash="not-used",
                        account_state="active",
                        failed_login_count=0,
                        created_at=datetime.now(UTC),
                    )
                )
            with patch.dict(
                os.environ, {"QA_CORE_DATABASE_URL": url, "QA_CORE_TESTING": "true"}, clear=True
            ):
                result = _pilot_database_component()
            engine.dispose()
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_ready_http_probe_returns_503_with_structured_dependency_detail(self) -> None:
        async def probe(path: str) -> httpx.Response:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                return await client.get(path)

        with patch.dict(
            os.environ, {"QA_CORE_ENV": "invalid", "QA_CORE_TESTING": "true"}, clear=True
        ):
            for path in ("/ready", "/api/v1/health/ready"):
                with self.subTest(path=path):
                    result = asyncio.run(probe(path))
                    self.assertEqual(result.status_code, 503)
                    self.assertEqual(result.json()["status"], "not_ready")
                    self.assertEqual(result.json()["components"][0]["state"], "UNAVAILABLE")
            self.assertEqual(asyncio.run(probe("/api/v1/health/live")).status_code, 200)
