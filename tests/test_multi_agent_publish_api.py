"""工作流发布 API 的公开合成回归（store 未配置与已配置两条路径）。"""

from __future__ import annotations

import unittest
from unittest.mock import patch

import httpx

from app.main import app, multi_agent_control_plane


def _get(path: str) -> httpx.Response:
    import asyncio

    async def send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.post(path)

    return asyncio.run(send())


class WorkflowPublishApiTests(unittest.TestCase):
    def test_publish_without_configured_store_returns_503(self) -> None:
        with patch("app.main.require_csrf", return_value=None):
            response = _get("/api/v1/workflows/structured-evidence/publish")

        self.assertEqual(response.status_code, 503)
        self.assertIn("request_id", response.text)

    def test_publish_with_store_returns_201_and_reloads_control_plane(self) -> None:
        class _FakeStore:
            def publish_workflow(self, *, workflow_key: str) -> str:
                return "definition-id"

            def control_plane(self):
                return multi_agent_control_plane

        with (
            patch("app.main.multi_agent_definition_store", _FakeStore()),
            patch("app.main.require_csrf", return_value=None),
        ):
            response = _get("/api/v1/workflows/structured-evidence/publish")

        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["workflow_key"], "structured-evidence")
        self.assertEqual(body["state"], "registered")

    def test_publish_requires_csrf(self) -> None:
        class _FakeStore:
            def publish_workflow(self, *, workflow_key: str) -> str:
                return "definition-id"

            def control_plane(self):
                return multi_agent_control_plane

        with patch("app.main.multi_agent_definition_store", _FakeStore()):
            response = _get("/api/v1/workflows/structured-evidence/publish")

        self.assertEqual(response.status_code, 403)
        self.assertIn("CSRF", response.text)


if __name__ == "__main__":
    unittest.main()
