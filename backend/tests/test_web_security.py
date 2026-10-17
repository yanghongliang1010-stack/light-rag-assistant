# =============================================================================
# QA Core 模块说明：backend/tests/test_web_security.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import os
import unittest
from unittest.mock import patch

from app.auth_service import SESSION_COOKIE_NAME
from app.main import MOCK_EXPERIENCE_USER_ID, current_user, login, logout
from app.schemas import LoginRequest
from app.web_security import (
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    https_enabled,
    issue_csrf_cookie,
    require_csrf,
)
from fastapi import HTTPException, Request, Response


def request_with(headers: dict[str, str]) -> Request:
    raw_headers = [(key.lower().encode(), value.encode()) for key, value in headers.items()]
    return Request({"type": "http", "method": "POST", "headers": raw_headers})


class WebSecurityTests(unittest.TestCase):
    def test_https_flag_controls_secure_cookie(self) -> None:
        with patch.dict(os.environ, {"QA_CORE_HTTPS_ENABLED": "true"}, clear=True):
            response = Response()
            issue_csrf_cookie(response)
        self.assertTrue(https_enabled() is False)
        self.assertIn("Secure", response.headers["set-cookie"])

    def test_csrf_requires_matching_cookie_and_header(self) -> None:
        token = "synthetic-csrf-token"
        require_csrf(
            request_with({"cookie": f"{CSRF_COOKIE_NAME}={token}", CSRF_HEADER_NAME: token})
        )
        with self.assertRaises(HTTPException) as context:
            require_csrf(request_with({"cookie": f"{CSRF_COOKIE_NAME}={token}"}))
        self.assertEqual(context.exception.status_code, 403)

    def test_login_session_cookie_uses_https_flag(self) -> None:
        fake_session = type(
            "Session", (), {"token": "synthetic-token", "user_id": "synthetic-user"}
        )()
        fake_service = type(
            "Service",
            (),
            {
                "session_ttl": __import__("datetime").timedelta(minutes=60),
                "login": lambda *_: fake_session,
                "account_identity": lambda *_: {"login_name": "admin", "role": "admin"},
            },
        )()
        with (
            patch("app.main.auth_service", fake_service),
            patch.dict(os.environ, {"QA_CORE_HTTPS_ENABLED": "true"}, clear=True),
        ):
            response = Response()
            login(LoginRequest(login_name="admin", password="synthetic-password"), response)
        cookies = response.headers.getlist("set-cookie")
        session_cookie = next(
            item for item in cookies if item.startswith(f"{SESSION_COOKIE_NAME}=")
        )
        self.assertIn("HttpOnly", session_cookie)
        self.assertIn("SameSite=strict", session_cookie)
        self.assertIn("Secure", session_cookie)

    def test_logout_returns_no_content_response_for_request_middleware(self) -> None:
        token = "synthetic-csrf-token"
        fake_service = type("Service", (), {"logout": lambda *_: None})()
        with patch("app.main.auth_service", fake_service):
            response = Response()
            returned = logout(
                request_with(
                    {
                        "cookie": f"{CSRF_COOKIE_NAME}={token}; {SESSION_COOKIE_NAME}=x",
                        CSRF_HEADER_NAME: token,
                    }
                ),
                response,
            )
        self.assertIs(returned, response)
        self.assertEqual(returned.status_code, 204)

    def test_mock_experience_identity_is_only_available_without_auth_service(self) -> None:
        request = Request({"type": "http", "method": "GET", "headers": []})
        with (
            patch("app.main.auth_service", None),
            patch("app.main.mock_system", object()),
        ):
            response = current_user(request)
        self.assertEqual(response.user_id, MOCK_EXPERIENCE_USER_ID)
