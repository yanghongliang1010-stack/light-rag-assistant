# =============================================================================
# QA Core 模块说明：backend/app/auth_registration.py
# 模块职责：为工作区新账号提供邮箱验证码和受控注册能力。
# 主要流程：限频发送验证码，验证邮箱与条款后创建账号并建立现有会话。
# 使用边界：验证码和邮箱摘要不写入日志；注册账号沿用现有工作区权限。
# =============================================================================
"""受限邮箱验证码注册；SMTP 只在显式启用并完整配置后调用。"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import smtplib
import ssl
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from uuid import uuid4

from sqlalchemy import func, insert, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app.auth_bootstrap import (
    AdminBootstrapError,
    app_user,
    auth_registration_challenge,
    auth_registration_ip_limit,
    auth_session,
    hash_password,
    normalize_login_name,
)
from app.auth_service import LoginSession, _token_digest
from app.settings import load_dotenv

# 原邮箱注册条款版本：TERMS_VERSION = "2026-10-10-v1"
TERMS_VERSION = "2026-10-13-v2"
CODE_TTL = timedelta(minutes=10)
RESEND_COOLDOWN = timedelta(seconds=60)
EMAIL_SEND_WINDOW = timedelta(hours=1)
EMAIL_SEND_LIMIT = 5
IP_SEND_LIMIT = 20
MAX_CODE_ATTEMPTS = 5
SESSION_TTL = timedelta(minutes=60)


class RegistrationError(ValueError):
    """注册流程对 HTTP 层公开的受控错误。"""


@dataclass(frozen=True)
class RegistrationSettings:
    enabled: bool
    ready: bool
    secret: bytes
    smtp_host: str
    smtp_port: int
    smtp_username: str
    smtp_password: str
    sender: str
    use_ssl: bool
    starttls: bool


@dataclass(frozen=True)
class RegistrationCodeResult:
    retry_after_seconds: int


def registration_settings() -> RegistrationSettings:
    load_dotenv()
    enabled = os.getenv("QA_CORE_PUBLIC_REGISTRATION_ENABLED", "false").strip().lower() == "true"
    secret_text = os.getenv("QA_CORE_REGISTRATION_CODE_SECRET", "").strip()
    smtp_host = os.getenv("QA_CORE_SMTP_HOST", "").strip()
    smtp_username = os.getenv("QA_CORE_SMTP_USERNAME", "").strip()
    smtp_password = os.getenv("QA_CORE_SMTP_PASSWORD", "").strip()
    sender = os.getenv("QA_CORE_SMTP_SENDER", "").strip()
    try:
        smtp_port = int(os.getenv("QA_CORE_SMTP_PORT", "587"))
    except ValueError:
        smtp_port = 0
    use_ssl = os.getenv("QA_CORE_SMTP_USE_SSL", "false").strip().lower() == "true"
    starttls = os.getenv("QA_CORE_SMTP_STARTTLS", "true").strip().lower() == "true"
    secret = secret_text.encode("utf-8") if len(secret_text) >= 32 else b""
    ready = bool(
        enabled
        and secret
        and smtp_host
        and 1 <= smtp_port <= 65535
        and smtp_username
        and smtp_password
        and sender
        and (use_ssl != starttls)
    )
    return RegistrationSettings(
        enabled=enabled,
        ready=ready,
        secret=secret,
        smtp_host=smtp_host,
        smtp_port=smtp_port,
        smtp_username=smtp_username,
        smtp_password=smtp_password,
        sender=sender,
        use_ssl=use_ssl,
        starttls=starttls,
    )


def registration_schema_ready(engine: Engine) -> bool:
    try:
        with engine.connect() as connection:
            revision = connection.exec_driver_sql(
                "SELECT version_num FROM alembic_version"
            ).scalar_one_or_none()
        # 原可用迁移集合到 0040；创作迁移不改变已注册账户合同。
        # return revision in {"0038_user_registration", "0039_product_catalog", "0040_external_sync"}
        return revision in {
            "0038_user_registration",
            "0039_product_catalog",
            "0040_external_sync",
            "0041_creative_workspace",
            "0042_account_access_history",
        }
    except Exception:
        return False


def account_registration_schema_ready(engine: Engine) -> bool:
    try:
        with engine.connect() as connection:
            return (
                connection.exec_driver_sql(
                    "SELECT version_num FROM alembic_version"
                ).scalar_one_or_none()
                == "0042_account_access_history"
            )
    except Exception:
        return False


def normalize_email(email: str) -> str:
    normalized = email.strip().casefold()
    if (
        len(normalized) > 320
        or not re.fullmatch(
            r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+",
            normalized,
        )
        or len(normalized.rsplit("@", 1)[0]) > 64
        or normalized.split("@", 1)[0].startswith(".")
        or normalized.split("@", 1)[0].endswith(".")
        or ".." in normalized.split("@", 1)[0]
    ):
        raise RegistrationError("请输入有效的邮箱地址。")
    return normalized


def _digest(secret: bytes, value: str, *, purpose: str) -> str:
    return hmac.new(secret, f"{purpose}:{value}".encode("utf-8"), hashlib.sha256).hexdigest()


def _advisory_lock_key(digest: str) -> int:
    return int.from_bytes(bytes.fromhex(digest[:16]), byteorder="big", signed=True)


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _send_email(settings: RegistrationSettings, email: str, code: str) -> None:
    message = EmailMessage()
    message["Subject"] = "QA Core 注册验证码"
    message["From"] = settings.sender
    message["To"] = email
    message.set_content(
        f"你的 QA Core 注册验证码是：{code}\n\n"
        "验证码 10 分钟内有效。若这不是你的操作，请忽略此邮件。"
    )
    context = ssl.create_default_context()
    if settings.use_ssl:
        smtp_connection = smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, timeout=10, context=context
        )
    else:
        smtp_connection = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10)
    with smtp_connection as smtp:
        if settings.starttls:
            smtp.starttls(context=context)
        smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)


class RegistrationService:
    """用认证数据库持久化限频窗口、验证码挑战和新账号。"""

    def __init__(self, engine: Engine, settings: RegistrationSettings | None = None) -> None:
        self.engine = engine
        self.settings = settings or registration_settings()

    @property
    def ready(self) -> bool:
        return self.settings.ready

    def register_account(
        self,
        *,
        login_name,
        password,
        password_confirmation,
        terms_accepted,
        terms_version,
        client_key,
        session_ttl=SESSION_TTL,
        now=None,
    ):
        """账号密码注册：角色固定为user；不读取或伪造邮箱，不发送邮件。"""
        if not self.settings.enabled:
            raise RegistrationError("账号注册暂未开放。")
        if not terms_accepted or terms_version != TERMS_VERSION:
            raise RegistrationError("请阅读并同意当前服务条款与隐私说明。")
        if password != password_confirmation or not 12 <= len(password) <= 256:
            raise RegistrationError("密码需为12–256个字符，且两次输入一致。")
        try:
            name = normalize_login_name(login_name)
        except AdminBootstrapError as error:
            raise RegistrationError(str(error)) from error
        current = now or datetime.now(UTC)
        digest = hashlib.sha256(("account-register:" + client_key[:256]).encode()).hexdigest()
        # 持久化尝试限额独立于账号写事务，重复／并发失败同样消耗限额。
        with self.engine.begin() as connection:
            if connection.dialect.name == "postgresql":
                connection.execute(select(func.pg_advisory_xact_lock(_advisory_lock_key(digest))))
            limit = (
                connection.execute(
                    select(auth_registration_ip_limit)
                    .where(auth_registration_ip_limit.c.client_digest == digest)
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            reset = (
                limit is None or _as_utc(limit["window_started_at"]) + EMAIL_SEND_WINDOW <= current
            )
            if limit and not reset and limit["send_count"] >= IP_SEND_LIMIT:
                raise RegistrationError("注册请求过于频繁，请稍后再试。")
            values = dict(
                window_started_at=current if reset else limit["window_started_at"],
                send_count=1 if reset else limit["send_count"] + 1,
            )
            if limit:
                connection.execute(
                    update(auth_registration_ip_limit)
                    .where(auth_registration_ip_limit.c.client_digest == digest)
                    .values(**values)
                )
            else:
                connection.execute(
                    insert(auth_registration_ip_limit).values(client_digest=digest, **values)
                )
        password_hash = hash_password(password)
        user_id, token = str(uuid4()), secrets.token_urlsafe(32)
        expires = current + session_ttl
        try:
            with self.engine.begin() as connection:
                connection.execute(
                    insert(app_user).values(
                        user_id=user_id,
                        login_name=name,
                        email=None,
                        role="user",
                        password_hash=password_hash,
                        account_state="active",
                        failed_login_count=0,
                        created_at=current,
                        accepted_terms_version=TERMS_VERSION,
                        accepted_terms_at=current,
                    )
                )
                connection.execute(
                    insert(auth_session).values(
                        session_id=str(uuid4()),
                        user_id=user_id,
                        token_digest=_token_digest(token),
                        issued_at=current,
                        expires_at=expires,
                        last_seen_at=current,
                    )
                )
        except IntegrityError:
            raise RegistrationError("用户名已被使用，请更换后重试。") from None
        return LoginSession(token=token, user_id=user_id, expires_at=expires)

    def send_code(
        self, email: str, client_key: str, *, now: datetime | None = None
    ) -> RegistrationCodeResult:
        if not self.ready:
            raise RegistrationError("注册暂不可用，请联系管理员完成邮件配置。")
        current_time = now or datetime.now(UTC)
        normalized_email = normalize_email(email)
        email_digest = _digest(self.settings.secret, normalized_email, purpose="email")
        client_digest = _digest(self.settings.secret, client_key[:256], purpose="client")
        code = f"{secrets.randbelow(1_000_000):06d}"
        code_digest = _digest(self.settings.secret, f"{email_digest}:{code}", purpose="code")

        # 锁定数据库中的邮箱与客户端限额记录后再发送，避免并发请求绕过冷却时间。
        with self.engine.begin() as connection:
            if connection.dialect.name == "postgresql":
                lock_keys = sorted(
                    {
                        _advisory_lock_key(email_digest),
                        _advisory_lock_key(client_digest),
                    }
                )
                for lock_key in lock_keys:
                    connection.execute(select(func.pg_advisory_xact_lock(lock_key)))
            connection.execute(
                auth_registration_challenge.delete().where(
                    auth_registration_challenge.c.expires_at < current_time - timedelta(days=1)
                )
            )
            connection.execute(
                auth_registration_ip_limit.delete().where(
                    auth_registration_ip_limit.c.window_started_at
                    < current_time - EMAIL_SEND_WINDOW
                )
            )
            client_limit = (
                connection.execute(
                    select(auth_registration_ip_limit)
                    .where(auth_registration_ip_limit.c.client_digest == client_digest)
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if (
                client_limit
                and _as_utc(client_limit["window_started_at"]) + EMAIL_SEND_WINDOW > current_time
            ):
                if int(client_limit["send_count"]) >= IP_SEND_LIMIT:
                    raise RegistrationError("验证码请求过于频繁，请稍后再试。")
            email_row = (
                connection.execute(
                    select(auth_registration_challenge)
                    .where(auth_registration_challenge.c.email_digest == email_digest)
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if email_row and _as_utc(email_row["sent_at"]) + RESEND_COOLDOWN > current_time:
                seconds = max(
                    1,
                    int(
                        (
                            _as_utc(email_row["sent_at"]) + RESEND_COOLDOWN - current_time
                        ).total_seconds()
                    ),
                )
                return RegistrationCodeResult(retry_after_seconds=seconds)
            if (
                email_row
                and _as_utc(email_row["window_started_at"]) + EMAIL_SEND_WINDOW > current_time
            ):
                if int(email_row["send_count"]) >= EMAIL_SEND_LIMIT:
                    raise RegistrationError("该邮箱的验证码请求已达上限，请一小时后再试。")

            existing_email = connection.scalar(
                select(app_user.c.user_id).where(app_user.c.email == normalized_email)
            )
            if not existing_email:
                # SMTP errors escape without persisting an unusable challenge.
                try:
                    _send_email(self.settings, normalized_email, code)
                except (OSError, smtplib.SMTPException, ValueError):
                    raise RegistrationError("验证码邮件发送失败，请稍后重试。") from None

            if client_limit is None:
                connection.execute(
                    insert(auth_registration_ip_limit).values(
                        client_digest=client_digest,
                        window_started_at=current_time,
                        send_count=1,
                    )
                )
            else:
                client_reset = (
                    _as_utc(client_limit["window_started_at"]) + EMAIL_SEND_WINDOW <= current_time
                )
                connection.execute(
                    update(auth_registration_ip_limit)
                    .where(auth_registration_ip_limit.c.client_digest == client_digest)
                    .values(
                        window_started_at=current_time
                        if client_reset
                        else _as_utc(client_limit["window_started_at"]),
                        send_count=1 if client_reset else int(client_limit["send_count"]) + 1,
                    )
                )

            if email_row is None:
                connection.execute(
                    insert(auth_registration_challenge).values(
                        email_digest=email_digest,
                        code_digest=code_digest,
                        created_at=current_time,
                        sent_at=current_time,
                        expires_at=current_time + CODE_TTL,
                        window_started_at=current_time,
                        send_count=1,
                        failed_attempts=0,
                        consumed_at=None,
                    )
                )
            else:
                window_reset = (
                    _as_utc(email_row["window_started_at"]) + EMAIL_SEND_WINDOW <= current_time
                )
                connection.execute(
                    update(auth_registration_challenge)
                    .where(auth_registration_challenge.c.email_digest == email_digest)
                    .values(
                        code_digest=code_digest,
                        sent_at=current_time,
                        expires_at=current_time + CODE_TTL,
                        window_started_at=current_time
                        if window_reset
                        else _as_utc(email_row["window_started_at"]),
                        send_count=1 if window_reset else int(email_row["send_count"]) + 1,
                        failed_attempts=0,
                        consumed_at=None,
                    )
                )
        return RegistrationCodeResult(retry_after_seconds=int(RESEND_COOLDOWN.total_seconds()))

    def register(
        self,
        *,
        login_name: str,
        email: str,
        password: str,
        password_confirmation: str,
        code: str,
        terms_accepted: bool,
        terms_version: str,
        session_ttl: timedelta = SESSION_TTL,
        now: datetime | None = None,
    ) -> LoginSession:
        if not self.ready:
            raise RegistrationError("注册暂不可用，请联系管理员完成邮件配置。")
        if not terms_accepted or terms_version != TERMS_VERSION:
            raise RegistrationError("请阅读并同意当前服务条款与隐私说明。")
        if password != password_confirmation:
            raise RegistrationError("两次输入的密码不一致。")
        if len(password) < 12 or len(password) > 256:
            raise RegistrationError("密码长度需要为 12 到 256 个字符。")
        if not (len(code) == 6 and code.isascii() and code.isdigit()):
            raise RegistrationError("验证码无效或已过期，请重新获取。")
        try:
            normalized_name = normalize_login_name(login_name)
            normalized_email = normalize_email(email)
        except AdminBootstrapError as error:
            raise RegistrationError(str(error)) from error
        except RegistrationError:
            raise

        current_time = now or datetime.now(UTC)
        email_digest = _digest(self.settings.secret, normalized_email, purpose="email")
        expected_digest = _digest(self.settings.secret, f"{email_digest}:{code}", purpose="code")
        token = secrets.token_urlsafe(32)
        user_id = str(uuid4())
        expires_at = current_time + session_ttl

        invalid_code = False
        try:
            with self.engine.begin() as connection:
                challenge = (
                    connection.execute(
                        select(auth_registration_challenge)
                        .where(auth_registration_challenge.c.email_digest == email_digest)
                        .with_for_update()
                    )
                    .mappings()
                    .one_or_none()
                )
                if (
                    challenge is None
                    or challenge["consumed_at"] is not None
                    or _as_utc(challenge["expires_at"]) <= current_time
                    or int(challenge["failed_attempts"]) >= MAX_CODE_ATTEMPTS
                ):
                    raise RegistrationError("验证码无效或已过期，请重新获取。")
                if not hmac.compare_digest(str(challenge["code_digest"]), expected_digest):
                    attempts = int(challenge["failed_attempts"]) + 1
                    connection.execute(
                        update(auth_registration_challenge)
                        .where(auth_registration_challenge.c.email_digest == email_digest)
                        .values(failed_attempts=attempts)
                    )
                    invalid_code = True
                else:
                    duplicate = connection.scalar(
                        select(app_user.c.user_id).where(
                            (app_user.c.login_name == normalized_name)
                            | (app_user.c.email == normalized_email)
                        )
                    )
                    if duplicate:
                        raise RegistrationError("登录名或邮箱已被使用，请更换后重试。")
                    password_hash = hash_password(password)
                    connection.execute(
                        insert(app_user).values(
                            user_id=user_id,
                            login_name=normalized_name,
                            email=normalized_email,
                            password_hash=password_hash,
                            account_state="active",
                            failed_login_count=0,
                            locked_until=None,
                            created_at=current_time,
                            disabled_at=None,
                            accepted_terms_version=TERMS_VERSION,
                            accepted_terms_at=current_time,
                        )
                    )
                    connection.execute(
                        update(auth_registration_challenge)
                        .where(auth_registration_challenge.c.email_digest == email_digest)
                        .values(consumed_at=current_time)
                    )
                    connection.execute(
                        insert(auth_session).values(
                            session_id=str(uuid4()),
                            user_id=user_id,
                            token_digest=_token_digest(token),
                            issued_at=current_time,
                            expires_at=expires_at,
                            revoked_at=None,
                            last_seen_at=current_time,
                            revocation_reason_code=None,
                        )
                    )
        except IntegrityError:
            raise RegistrationError("登录名或邮箱已被使用，请更换后重试。") from None
        if invalid_code:
            raise RegistrationError("验证码无效或已过期，请重新获取。")
        return LoginSession(token=token, user_id=user_id, expires_at=expires_at)
