# =============================================================================
# QA Core 模块说明：backend/tests/test_feedback_api.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""反馈 API 的进程内公开合成烟测。"""

from __future__ import annotations

import asyncio
import unittest
from unittest.mock import patch

import httpx
from app.auth_service import SESSION_COOKIE_NAME, AuthenticationError
from app.feedback_store import InMemoryFeedbackStore
from app.main import app
from app.operational_observability import InMemoryOperationalObservabilityStore
from app.web_security import CSRF_COOKIE_NAME, CSRF_HEADER_NAME


async def _request(
    method: str,
    path: str,
    payload: dict | None = None,
    *,
    headers: dict[str, str] | None = None,
    cookies: dict[str, str] | None = None,
) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
        headers=headers,
        cookies=cookies,
    ) as client:
        return await client.request(method, path, json=payload)


class _FeedbackAuthService:
    def account_identity(self, user_id):
        return {"login_name": user_id, "role": "admin"}

    def authenticated_user(self, token: str) -> str:
        if token == "synthetic-valid-session":
            return "owner.admin"
        raise AuthenticationError("AUTH_REQUIRED")


class FeedbackApiTests(unittest.TestCase):
    def test_feedback_creates_a_safe_improvement_candidate_that_needs_human_confirmation(
        self,
    ) -> None:
        feedback = InMemoryFeedbackStore()
        observability = InMemoryOperationalObservabilityStore()
        with (
            patch("app.main.feedback_store", feedback),
            patch("app.main.operational_observability_store", observability),
        ):
            created = asyncio.run(
                _request(
                    "POST",
                    "/api/v1/feedback",
                    {
                        "session_id": "web-synthetic-session",
                        "feedback_kind": "needs_improvement",
                        "category": "routing",
                    },
                )
            )
            self.assertEqual(created.status_code, 201)
            candidates = asyncio.run(_request("GET", "/api/v1/admin/observability/improvements"))
            self.assertEqual(candidates.status_code, 200, candidates.text)
            candidate = candidates.json()[0]
            self.assertEqual(candidate["status"], "proposed")
            self.assertNotIn("session_id", candidates.text)
            approved = asyncio.run(
                _request(
                    "PATCH",
                    f"/api/v1/admin/observability/improvements/{candidate['candidate_id']}",
                    {"action": "approve", "expected_row_version": candidate["row_version"]},
                )
            )
            self.assertEqual(approved.status_code, 200, approved.text)
            included = asyncio.run(
                _request(
                    "PATCH",
                    f"/api/v1/admin/observability/improvements/{candidate['candidate_id']}",
                    {
                        "action": "include_in_baseline",
                        "expected_row_version": approved.json()["row_version"],
                    },
                )
            )
        self.assertEqual(included.status_code, 200, included.text)
        self.assertEqual(included.json()["status"], "included_in_baseline")
        self.assertTrue(included.json()["baseline_ref"].startswith("eval-"))

    def test_submit_list_and_update_feedback_with_safe_references(self) -> None:
        store = InMemoryFeedbackStore()
        with patch("app.main.feedback_store", store):
            created = asyncio.run(
                _request(
                    "POST",
                    "/api/v1/feedback",
                    {
                        "session_id": "web-synthetic-session",
                        "feedback_kind": "needs_improvement",
                        "category": "routing",
                    },
                )
            )
            self.assertEqual(created.status_code, 201)
            body = created.json()
            self.assertEqual(body["persistence"], "mock_ephemeral")
            self.assertNotIn("comment", body)

            listed = asyncio.run(_request("GET", "/api/v1/admin/feedback"))
            self.assertEqual(listed.status_code, 200)
            self.assertEqual(len(listed.json()), 1)

            updated = asyncio.run(
                _request(
                    "PATCH",
                    f"/api/v1/admin/feedback/{body['feedback_id']}",
                    {
                        "status": "in_review",
                        "expected_row_version": body["row_version"],
                        "resolution_code": "TRIAGE_PENDING",
                    },
                )
            )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["status"], "in_review")

    def test_feedback_rejects_body_not_in_contract(self) -> None:
        with patch("app.main.feedback_store", InMemoryFeedbackStore()):
            response = asyncio.run(
                _request(
                    "POST",
                    "/api/v1/feedback",
                    {
                        "session_id": "web-synthetic-session",
                        "feedback_kind": "helpful",
                        "category": "other",
                        "comment": "this must not be accepted",
                    },
                )
            )
        self.assertEqual(response.status_code, 422)

    def test_feedback_requires_login_and_csrf_when_auth_is_enabled(self) -> None:
        payload = {
            "session_id": "web-synthetic-session",
            "feedback_kind": "helpful",
            "category": "other",
        }
        session_cookies = {SESSION_COOKIE_NAME: "synthetic-valid-session"}
        csrf_cookies = {**session_cookies, CSRF_COOKIE_NAME: "synthetic-csrf-token"}
        csrf_headers = {CSRF_HEADER_NAME: "synthetic-csrf-token"}
        with (
            patch("app.main.feedback_store", InMemoryFeedbackStore()),
            patch("app.main.auth_service", _FeedbackAuthService()),
        ):
            unauthenticated = asyncio.run(_request("POST", "/api/v1/feedback", payload))
            no_csrf = asyncio.run(
                _request("POST", "/api/v1/feedback", payload, cookies=session_cookies)
            )
            authenticated = asyncio.run(
                _request(
                    "POST",
                    "/api/v1/feedback",
                    payload,
                    headers=csrf_headers,
                    cookies=csrf_cookies,
                )
            )
            admin_list = asyncio.run(
                _request("GET", "/api/v1/admin/feedback", cookies=session_cookies)
            )
        self.assertEqual(unauthenticated.status_code, 401)
        self.assertEqual(no_csrf.status_code, 403)
        self.assertEqual(authenticated.status_code, 201)
        self.assertEqual(authenticated.json()["created_by_username"], "owner.admin")
        self.assertEqual(admin_list.status_code, 200)


if __name__ == "__main__":
    unittest.main()
