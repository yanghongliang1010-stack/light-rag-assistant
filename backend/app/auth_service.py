# =============================================================================
# QA Core 模块说明：backend/app/auth_service.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""受控登录、退出、会话过期与失败次数限制。"""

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
    app_user_preference,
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


@dataclass(frozen=True)
class AccountProfile:
    """当前登录账号可安全展示的资料；不包含密码、会话或联系方式正文。"""

    user_id: str
    login_name: str
    account_state: str
    created_at: datetime
    email_configured: bool
    phone_configured: bool
    wechat_bound: bool
    identity_state: str
    language: str
    theme: str
    preference_persistence: str
    role: str = "user"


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
                connection.execute(
                    select(app_user)
                    .where(app_user.c.login_name == normalized_name)
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if user is None or user["account_state"] != "active":
                failure_reason = "INVALID_CREDENTIALS"
            elif _is_after(user["locked_until"], current_time):
                failure_reason = "LOGIN_TEMPORARILY_LOCKED"
            elif not password_matches(user["password_hash"], password):
                # 已过期的锁定开启新窗口，不能让历史计数把第一次失败再次锁定。
                failed_count = (
                    1 if user["locked_until"] is not None else int(user["failed_login_count"]) + 1
                )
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
                    select(auth_session.c.session_id, auth_session.c.user_id)
                    .join(app_user, app_user.c.user_id == auth_session.c.user_id)
                    .where(
                        and_(
                            auth_session.c.token_digest == _token_digest(token),
                            auth_session.c.revoked_at.is_(None),
                            auth_session.c.expires_at > current_time,
                            app_user.c.account_state == "active",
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

    def account_identity(self, user_id: str) -> dict:
        with self.engine.connect() as connection:
            row = (
                connection.execute(
                    select(app_user.c.login_name, app_user.c.role).where(
                        app_user.c.user_id == user_id, app_user.c.account_state == "active"
                    )
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            raise AuthenticationError("AUTH_REQUIRED")
        return dict(row)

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

    def account_profile(self, user_id: str) -> AccountProfile:
        """读取本人资料和低风险界面偏好，绝不返回密码、令牌或联系方式正文。"""
        with self.engine.begin() as connection:
            user = (
                connection.execute(
                    select(
                        app_user.c.user_id,
                        app_user.c.login_name,
                        app_user.c.role,
                        app_user.c.email,
                        app_user.c.account_state,
                        app_user.c.created_at,
                    ).where(app_user.c.user_id == user_id)
                )
                .mappings()
                .one_or_none()
            )
            if user is None:
                raise AuthenticationError("AUTH_REQUIRED")
            preference = (
                connection.execute(
                    select(
                        app_user_preference.c.language,
                        app_user_preference.c.theme,
                    ).where(app_user_preference.c.user_id == user_id)
                )
                .mappings()
                .one_or_none()
            )
        return AccountProfile(
            user_id=str(user["user_id"]),
            login_name=str(user["login_name"]),
            account_state=str(user["account_state"]),
            created_at=user["created_at"],
            # 邮箱只以登记状态返回，避免 API 或页面回显认证邮箱。
            email_configured=bool(user["email"]),
            phone_configured=False,
            wechat_bound=False,
            # 原身份按email判定：identity_state="registered_account" if user["email"] else "owner_account",
            identity_state="owner_account" if user["role"] == "admin" else "registered_account",
            role=user["role"],
            language=str(preference["language"]) if preference else "system",
            theme=str(preference["theme"]) if preference else "system",
            preference_persistence="postgresql_persisted",
        )

    def update_account_preferences(
        self,
        user_id: str,
        *,
        language: str,
        theme: str,
        now: datetime | None = None,
    ) -> AccountProfile:
        """仅持久化语言和主题这两项低风险偏好；不处理联系方式或身份资料写入。"""
        current_time = now or datetime.now(UTC)
        with self.engine.begin() as connection:
            user_exists = connection.scalar(
                select(app_user.c.user_id).where(app_user.c.user_id == user_id)
            )
            if user_exists is None:
                raise AuthenticationError("AUTH_REQUIRED")
            preference_exists = connection.scalar(
                select(app_user_preference.c.user_id).where(
                    app_user_preference.c.user_id == user_id
                )
            )
            values = {"language": language, "theme": theme, "updated_at": current_time}
            if preference_exists is None:
                connection.execute(app_user_preference.insert().values(user_id=user_id, **values))
            else:
                connection.execute(
                    update(app_user_preference)
                    .where(app_user_preference.c.user_id == user_id)
                    .values(**values)
                )
        return self.account_profile(user_id)


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def service_from_environment() -> AuthenticationService | None:
    """创建认证服务；Pilot 缺少数据库时必须失败关闭。"""
    load_dotenv()
    if os.getenv("QA_CORE_TESTING", "false").lower() == "true":
        return None
    database_url = os.getenv("QA_CORE_DATABASE_URL", "")
    if not database_url:
        if os.getenv("QA_CORE_ENV", "").strip().lower() == "pilot":
            raise RuntimeError("PILOT_DATABASE_URL_REQUIRED_FOR_AUTH")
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
