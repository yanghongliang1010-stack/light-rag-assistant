# =============================================================================
# QA Core 模块说明：backend/app/web_security.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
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
