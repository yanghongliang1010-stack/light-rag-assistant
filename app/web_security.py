"""浏览器 Cookie 与 CSRF 的最小安全策略。"""

from __future__ import annotations

import hmac
import os
import secrets

from fastapi import HTTPException, Request, Response, status

CSRF_COOKIE_NAME = "qa_core_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"


def https_enabled() -> bool:
    return os.getenv("QA_CORE_HTTPS_ENABLED", "false").strip().lower() == "true"


def issue_csrf_cookie(response: Response) -> str:
    token = secrets.token_urlsafe(32)
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=token,
        httponly=False,
        samesite="strict",
        secure=https_enabled(),
        path="/",
    )
    return token


def require_csrf(request: Request) -> None:
    cookie_token = request.cookies.get(CSRF_COOKIE_NAME, "")
    header_token = request.headers.get(CSRF_HEADER_NAME, "")
    if not cookie_token or not header_token or not hmac.compare_digest(cookie_token, header_token):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF 校验失败。")
