# =============================================================================
# QA Core 模块说明：backend/app/auth_bootstrap.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""本机工作区账号、短期注册验证码与受控管理员初始化规则。"""

from __future__ import annotations

import os
import re
from datetime import UTC, datetime
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.low_level import Type
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Uuid,
    func,
    insert,
    select,
)
from sqlalchemy.engine import Connection

from app.settings import load_dotenv

AUTH_FOUNDATION_REVISION = "0002_auth_sessions_lockout"
AUTH_COMPATIBLE_REVISIONS = {
    AUTH_FOUNDATION_REVISION,
    "0003_import_admission",
    "0004_candidate_facts",
    "0005_import_checkpoints",
    "0006_import_batch_idempotency",
    "0007_retryable_import_attempts",
    "0008_import_quarantine_reports",
    "0009_current_published_version_guard",
    "0010_question_execution_versions",
    "0011_correlation_ids",
    "0012_preserve_source_money_precision",
    "0013_authorized_knowledge_base",
    "0014_multi_agent_registry",
    "0015_agent_run_records",
    "0016_multi_domain_fusion",
    "0017_persistent_conversation_context",
    "0018_agent_release_governance",
    "0019_assistant_feedback",
    "0020_release_candidate_workflow_lock",
    "0021_agent_run_trace_metadata",
    "0022_feedback_execution_fk",
    "0023_agent_definition_skill_names",
    "0024_agent_run_execution_agent_key",
    "0025_release_candidate_reviewed_contract_ref",
    "0026_agent_run_idempotency_ref",
    "0027_agent_lifecycle_effective_from",
    "0028_operational_observability",
    "0029_product_inventory_tool_registration",
    "0030_knowledge_parent_child_multimodal_chunks",
    "0031_knowledge_base_chunking_config",
    "0032_knowledge_persisted_vector_index",
    "0033_knowledge_document_content_md5",
    "0034_manual_inventory_snapshot_import",
    "0035_import_connector_drafts",
    "0036_user_profile_preferences",
    "0037_import_delivery_leases",
    "0038_user_registration",
    "0039_product_catalog",
    "0040_external_sync",
    "0041_creative_workspace",
    "0042_account_access_history",
}
load_dotenv()
PUBLIC_REGISTRATION_ENABLED = (
    os.getenv("QA_CORE_PUBLIC_REGISTRATION_ENABLED", "false").strip().lower() == "true"
)
LOGIN_NAME_PATTERN = re.compile(r"[a-z][a-z0-9_.-]{2,63}")

metadata = MetaData()
app_user = Table(
    "app_user",
    metadata,
    Column("user_id", Uuid(as_uuid=False), primary_key=True),
    Column("login_name", String(64), nullable=False, unique=True),
    Column("email", String(320), nullable=True, unique=True),
    Column("role", String(16), nullable=False, server_default="user"),
    Column("password_hash", String(512), nullable=False),
    Column("account_state", String(16), nullable=False),
    Column("failed_login_count", Integer(), nullable=False, default=0),
    Column("locked_until", DateTime(timezone=True), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("disabled_at", DateTime(timezone=True), nullable=True),
    Column("accepted_terms_version", String(64), nullable=True),
    Column("accepted_terms_at", DateTime(timezone=True), nullable=True),
    CheckConstraint("role IN ('admin', 'user')", name="ck_app_user_role"),
    CheckConstraint("account_state IN ('active', 'disabled')", name="ck_app_user_account_state"),
)
auth_registration_challenge = Table(
    "auth_registration_challenge",
    metadata,
    Column("email_digest", String(64), primary_key=True),
    Column("code_digest", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("sent_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("window_started_at", DateTime(timezone=True), nullable=False),
    Column("send_count", Integer(), nullable=False, default=1),
    Column("failed_attempts", Integer(), nullable=False, default=0),
    Column("consumed_at", DateTime(timezone=True), nullable=True),
    CheckConstraint("send_count >= 1", name="ck_auth_registration_send_count"),
    CheckConstraint("failed_attempts >= 0", name="ck_auth_registration_failed_attempts"),
)
Index("ix_auth_registration_challenge_expiry", auth_registration_challenge.c.expires_at)
auth_registration_ip_limit = Table(
    "auth_registration_ip_limit",
    metadata,
    Column("client_digest", String(64), primary_key=True),
    Column("window_started_at", DateTime(timezone=True), nullable=False),
    Column("send_count", Integer(), nullable=False, default=1),
    CheckConstraint("send_count >= 1", name="ck_auth_registration_ip_send_count"),
)
auth_session = Table(
    "auth_session",
    metadata,
    Column("session_id", Uuid(as_uuid=False), primary_key=True),
    Column("user_id", Uuid(as_uuid=False), ForeignKey("app_user.user_id"), nullable=False),
    Column("token_digest", String(64), nullable=False, unique=True),
    Column("issued_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("revoked_at", DateTime(timezone=True), nullable=True),
    Column("last_seen_at", DateTime(timezone=True), nullable=True),
    Column("revocation_reason_code", String(64), nullable=True),
)
app_user_preference = Table(
    "app_user_preference",
    metadata,
    Column("user_id", Uuid(as_uuid=False), ForeignKey("app_user.user_id"), primary_key=True),
    Column("language", String(16), nullable=False, default="system"),
    Column("theme", String(16), nullable=False, default="system"),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("language IN ('system', 'zh-CN')", name="ck_app_user_preference_language"),
    CheckConstraint("theme IN ('system', 'light', 'dark')", name="ck_app_user_preference_theme"),
)

_password_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65_536,
    parallelism=1,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)


class AdminBootstrapError(ValueError):
    """管理员预置被受控规则拒绝时使用的无敏感信息错误。"""


def normalize_login_name(login_name: str) -> str:
    """将登录名规范为稳定 ASCII 标识，拒绝邮箱、手机号和空白输入。"""
    normalized = login_name.strip().casefold()
    if not LOGIN_NAME_PATTERN.fullmatch(normalized):
        raise AdminBootstrapError(
            "登录名必须是 3-64 位小写字母开头的字母、数字、点、下划线或连字符。"
        )
    return normalized


def hash_password(password: str) -> str:
    """生成 Argon2id PHC 字符串；调用方不得记录或回显传入密码。"""
    if len(password) < 12:
        raise AdminBootstrapError("密码长度至少为 12 个字符。")
    return _password_hasher.hash(password)


def password_matches(password_hash: str, password: str) -> bool:
    """仅供后续登录实现验证；当前不暴露 HTTP 登录接口。"""
    try:
        return _password_hasher.verify(password_hash, password)
    except Exception:
        return False


def database_is_at_auth_foundation(connection: Connection) -> bool:
    """检查迁移版本，不创建表、不尝试修复数据库。"""
    try:
        revision = connection.exec_driver_sql(
            "SELECT version_num FROM alembic_version"
        ).scalar_one()
    except Exception:
        return False
    return revision in AUTH_COMPATIBLE_REVISIONS


def create_initial_admin(connection: Connection, *, login_name: str, password: str) -> str:
    """仅在已迁移且空的账号表中创建一次唯一管理员。"""
    if not database_is_at_auth_foundation(connection):
        raise AdminBootstrapError("数据库未处于管理员基础迁移版本，拒绝创建账号。")
    if connection.scalar(select(func.count()).select_from(app_user)) != 0:
        raise AdminBootstrapError("账号表不是空的，拒绝重复初始化。")

    normalized_login_name = normalize_login_name(login_name)
    password_hash = hash_password(password)
    user_id = str(uuid4())
    # 旧基础迁移尚无role列，保留管理员引导的向后兼容。
    from sqlalchemy import inspect

    role_values = (
        {"role": "admin"}
        if any(c["name"] == "role" for c in inspect(connection).get_columns("app_user"))
        else {}
    )
    connection.execute(
        insert(app_user).values(
            **role_values,
            user_id=user_id,
            login_name=normalized_login_name,
            password_hash=password_hash,
            account_state="active",
            failed_login_count=0,
            locked_until=None,
            created_at=datetime.now(UTC),
            disabled_at=None,
        )
    )
    return user_id
