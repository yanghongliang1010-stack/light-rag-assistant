"""区分进程存活与当前范围内依赖就绪状态，不建立任何外部连接。"""

from __future__ import annotations

import os

from sqlalchemy import text

from app.auth_bootstrap import database_is_at_auth_foundation
from app.runtime_reliability import create_runtime_engine
from app.schemas import DependencyStatusResponse, LivenessResponse, ReadinessResponse

SERVICE_NAME = "nes-ai-qa-core"
SERVICE_VERSION = "1.1.0"
SUPPORTED_ENVIRONMENTS = frozenset({"dev", "test", "pilot"})


def liveness() -> LivenessResponse:
    """只证明当前 Python 进程可以执行健康处理器。"""
    return LivenessResponse(status="ok", service=SERVICE_NAME, version=SERVICE_VERSION)


def readiness() -> ReadinessResponse:
    """报告当前环境可用范围；Pilot 仅验证登录所需的本机数据库。"""
    environment = os.getenv("QA_CORE_ENV", "dev").strip().lower() or "dev"
    if environment not in SUPPORTED_ENVIRONMENTS:
        return ReadinessResponse(
            status="not_ready",
            environment=environment,
            profile="invalid_environment",
            components=[
                DependencyStatusResponse(
                    name="environment",
                    state="UNAVAILABLE",
                    required=True,
                    reason="QA_CORE_ENV 必须是 dev、test 或 pilot。",
                )
            ],
        )

    if environment == "pilot":
        database = _pilot_database_component()
        return ReadinessResponse(
            status="ready" if database.state == "READY" else "not_ready",
            environment=environment,
            profile="pilot_login_only",
            components=[
                database,
                DependencyStatusResponse(
                    name="redis",
                    state="NOT_REQUIRED",
                    required=False,
                    reason="当前仅验证登录；真实异步导入前必须单独启用 Redis。",
                ),
                DependencyStatusResponse(
                    name="worker",
                    state="NOT_REQUIRED",
                    required=False,
                    reason="当前仅验证登录；真实数据导入前必须单独启动 Worker。",
                ),
                DependencyStatusResponse(
                    name="external_ai",
                    state="DISABLED_BY_POLICY",
                    required=False,
                    reason="DataCo Pilot 禁止外部 LLM、Embedding 与 Rerank。",
                ),
            ],
        )

    return ReadinessResponse(
        status="ready",
        environment=environment,
        profile="public_demo",
        components=[
            DependencyStatusResponse(
                name="public_demo",
                state="READY",
                required=True,
                reason="公开合成数据演示不依赖 PostgreSQL、Redis 或 Worker。",
            ),
            DependencyStatusResponse(
                name="database",
                state="NOT_REQUIRED",
                required=False,
                reason="正式数据库尚未接入公开演示链路。",
            ),
            DependencyStatusResponse(
                name="external_ai",
                state="DISABLED_BY_POLICY",
                required=False,
                reason="测试和默认本地演示不调用外部 AI。",
            ),
        ],
    )


def _pilot_database_component() -> DependencyStatusResponse:
    """只读验证本机认证库；不读取账号、会话或业务事实。"""
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    if not database_url:
        return DependencyStatusResponse(
            name="database",
            state="UNAVAILABLE",
            required=True,
            reason="Pilot 登录未配置数据库连接。",
        )
    engine = None
    try:
        engine = create_runtime_engine(database_url)
        with engine.connect() as connection:
            if not database_is_at_auth_foundation(connection):
                return DependencyStatusResponse(
                    name="database",
                    state="UNAVAILABLE",
                    required=True,
                    reason="Pilot 数据库迁移版本不兼容登录。",
                )
            active_admin_count = connection.execute(
                text("SELECT count(*) FROM app_user WHERE account_state = 'active'")
            ).scalar_one()
        if int(active_admin_count) < 1:
            return DependencyStatusResponse(
                name="database",
                state="UNAVAILABLE",
                required=True,
                reason="Pilot 数据库没有可登录的管理员账号。",
            )
    except Exception:
        return DependencyStatusResponse(
            name="database",
            state="UNAVAILABLE",
            required=True,
            reason="Pilot 数据库认证检查不可用。",
        )
    finally:
        if engine is not None:
            engine.dispose()
    return DependencyStatusResponse(
        name="database",
        state="READY",
        required=True,
        reason="本机认证库、兼容迁移和活动管理员已通过只读检查。",
    )
