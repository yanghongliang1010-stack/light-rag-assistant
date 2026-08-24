"""受控登录、退出、会话过期与失败次数限制；不提供注册。"""

from __future__ import annotations

import hashlib
import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import and_, select, update
from sqlalchemy.engine import Engine

from app.auth_bootstrap import (
    AdminBootstrapError,
    app_user,
    auth_session,
    normalize_login_name,
    password_matches,
)
from app.runtime_reliability import create_runtime_engine
from app.settings import load_dotenv

MAX_FAILED_LOGINS = 5
LOCKOUT_DURATION = timedelta(minutes=15)
DEFAULT_SESSION_TTL = timedelta(minutes=60)
SESSION_COOKIE_NAME = "qa_core_session"


class AuthenticationError(ValueError):
    """只向调用方暴露受控认证原因码。"""

    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True)
class LoginSession:
    token: str
    user_id: str
    expires_at: datetime


class AuthenticationService:
    def __init__(self, engine: Engine, *, session_ttl: timedelta = DEFAULT_SESSION_TTL) -> None:
        self.engine = engine
        self.session_ttl = session_ttl

    def login(self, login_name: str, password: str, *, now: datetime | None = None) -> LoginSession:
        current_time = now or datetime.now(UTC)
        try:
            normalized_name = normalize_login_name(login_name)
        except AdminBootstrapError as error:
            raise AuthenticationError("INVALID_CREDENTIALS") from error
        failure_reason: str | None = None
        with self.engine.begin() as connection:
            user = (
                connection.execute(select(app_user).where(app_user.c.login_name == normalized_name))
                .mappings()
                .one_or_none()
            )
            if user is None or user["account_state"] != "active":
                failure_reason = "INVALID_CREDENTIALS"
            elif _is_after(user["locked_until"], current_time):
                failure_reason = "LOGIN_TEMPORARILY_LOCKED"
            elif not password_matches(user["password_hash"], password):
                failed_count = int(user["failed_login_count"]) + 1
                locked_until = (
                    current_time + LOCKOUT_DURATION if failed_count >= MAX_FAILED_LOGINS else None
                )
                connection.execute(
                    update(app_user)
                    .where(app_user.c.user_id == user["user_id"])
                    .values(failed_login_count=failed_count, locked_until=locked_until)
                )
                failure_reason = (
                    "LOGIN_TEMPORARILY_LOCKED" if locked_until else "INVALID_CREDENTIALS"
                )
            else:
                token = secrets.token_urlsafe(32)
                expires_at = current_time + self.session_ttl
                connection.execute(
                    update(app_user)
                    .where(app_user.c.user_id == user["user_id"])
                    .values(failed_login_count=0, locked_until=None)
                )
                connection.execute(
                    auth_session.insert().values(
                        session_id=str(uuid4()),
                        user_id=user["user_id"],
                        token_digest=_token_digest(token),
                        issued_at=current_time,
                        expires_at=expires_at,
                        revoked_at=None,
                        last_seen_at=current_time,
                        revocation_reason_code=None,
                    )
                )
        if failure_reason is not None:
            raise AuthenticationError(failure_reason)
        return LoginSession(token=token, user_id=user["user_id"], expires_at=expires_at)

    def authenticated_user(self, token: str, *, now: datetime | None = None) -> str:
        current_time = now or datetime.now(UTC)
        with self.engine.begin() as connection:
            session = (
                connection.execute(
                    select(auth_session.c.session_id, auth_session.c.user_id).where(
                        and_(
                            auth_session.c.token_digest == _token_digest(token),
                            auth_session.c.revoked_at.is_(None),
                            auth_session.c.expires_at > current_time,
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            if session is None:
                raise AuthenticationError("AUTH_REQUIRED")
            connection.execute(
                update(auth_session)
                .where(auth_session.c.session_id == session["session_id"])
                .values(last_seen_at=current_time)
            )
        return session["user_id"]

    def logout(self, token: str, *, now: datetime | None = None) -> None:
        current_time = now or datetime.now(UTC)
        with self.engine.begin() as connection:
            connection.execute(
                update(auth_session)
                .where(
                    and_(
                        auth_session.c.token_digest == _token_digest(token),
                        auth_session.c.revoked_at.is_(None),
                    )
                )
                .values(revoked_at=current_time, revocation_reason_code="LOGOUT")
            )


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def service_from_environment() -> AuthenticationService | None:
    """仅在有明确数据库配置时创建认证服务；不连接或创建数据库。"""
    load_dotenv()
    if os.getenv("QA_CORE_TESTING", "false").lower() == "true":
        return None
    database_url = os.getenv("QA_CORE_DATABASE_URL", "")
    if not database_url:
        return None
    ttl_minutes = int(os.getenv("QA_CORE_SESSION_TTL_MINUTES", "60"))
    if ttl_minutes < 1 or ttl_minutes > 1_440:
        raise ValueError("QA_CORE_SESSION_TTL_MINUTES 必须在 1 到 1440 之间。")
    return AuthenticationService(
        create_runtime_engine(database_url), session_ttl=timedelta(minutes=ttl_minutes)
    )


def _is_after(value: datetime | None, reference: datetime) -> bool:
    if value is None:
        return False
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value > reference
