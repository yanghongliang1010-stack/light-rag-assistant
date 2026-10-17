"""慢鉴权不能阻塞匿名存活探针；只使用合成Cookie和假数据库等待。"""

import asyncio
import time
import unittest
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from app.auth_service import AuthenticationError
from app.main import app


class ResponsivenessTests(unittest.IsolatedAsyncioTestCase):
    async def test_slow_auth_does_not_block_health(self):
        release = Event()

        def blocked_auth(token):
            release.wait(timeout=1)
            return "synthetic-owner"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            client.cookies.set("qa_core_session", "synthetic-token")
            with (
                patch(
                    "app.main.auth_service",
                    SimpleNamespace(
                        authenticated_user=blocked_auth,
                        account_identity=lambda _: {
                            "login_name": "synthetic-owner",
                            "role": "admin",
                        },
                    ),
                ),
                patch(
                    "app.main._require_catalog", return_value=SimpleNamespace(revision=lambda: 1)
                ),
            ):
                began = time.monotonic()
                pending = asyncio.create_task(client.get("/api/v1/catalog/revision"))
                try:
                    await asyncio.sleep(0.01)
                    response = await client.get("/api/v1/health/live")
                    self.assertEqual(response.status_code, 200)
                    self.assertLess(time.monotonic() - began, 0.5)
                finally:
                    release.set()
                    result = await pending
                self.assertEqual(result.status_code, 200)

    async def test_timeout_denies_protected_handler_and_keeps_health_available(self):
        release = Event()

        def blocked_auth(token):
            release.wait(timeout=1)
            return "synthetic-owner"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            client.cookies.set("qa_core_session", "synthetic-token")
            with (
                patch(
                    "app.main.auth_service",
                    SimpleNamespace(
                        authenticated_user=blocked_auth,
                        account_identity=lambda _: {
                            "login_name": "synthetic-owner",
                            "role": "admin",
                        },
                    ),
                ),
                patch("app.main.AUTH_CHECK_TIMEOUT_SECONDS", 0.03),
                patch("app.main._require_catalog") as catalogue,
            ):
                try:
                    response = await client.get("/api/v1/catalog/revision")
                    self.assertEqual(response.status_code, 503)
                    self.assertIn("登录状态暂时无法验证", response.json()["detail"])
                    catalogue.assert_not_called()
                    self.assertEqual((await client.get("/api/v1/health/live")).status_code, 200)
                finally:
                    release.set()

    async def test_failed_auth_never_calls_protected_handler(self):
        def invalid_auth(token):
            raise AuthenticationError("AUTH_REQUIRED")

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            client.cookies.set("qa_core_session", "synthetic-token")
            with (
                patch("app.main.auth_service", SimpleNamespace(authenticated_user=invalid_auth)),
                patch("app.main._require_catalog") as catalogue,
            ):
                self.assertEqual((await client.get("/api/v1/catalog/revision")).status_code, 401)
                catalogue.assert_not_called()
