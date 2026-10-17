# =============================================================================
# QA Core 模块说明：backend/app/readiness.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""区分进程存活与当前范围内依赖就绪状态。

除 Pilot 就绪检查会对本机回环 PostgreSQL 与 Redis 建立有界只读探测外，
不连接外部服务。
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import redis
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from redis.backoff import NoBackoff
from redis.retry import Retry
from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.runtime_reliability import create_runtime_engine, get_celery_reliability_settings
from app.schemas import DependencyStatusResponse, LivenessResponse, ReadinessResponse
from app.settings import get_mixed_model_settings
from app.worker_heartbeat import heartbeat_max_age_seconds, worker_heartbeat_age_seconds

SERVICE_NAME = "nes-ai-qa-core"
SERVICE_VERSION = "1.4.0"
SUPPORTED_ENVIRONMENTS = frozenset({"dev", "test", "pilot"})


def liveness() -> LivenessResponse:
    """只证明当前 Python 进程可以执行健康处理器。"""
    return LivenessResponse(status="ok", service=SERVICE_NAME, version=SERVICE_VERSION)


def readiness() -> ReadinessResponse:
    """报告当前环境可用范围；Pilot 报告数据库与 Redis 的真实探测结果。"""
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
        # PostgreSQL and Redis are independent, bounded local probes.  Run them
        # together so a healthy Pilot is not incorrectly declared unavailable by
        # an upstream health-check timeout equal to one individual probe limit.
        # Keep the result order stable for the documented API contract.
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="qa-core-ready") as executor:
            database_future = executor.submit(_pilot_database_component)
            broker_future = executor.submit(_pilot_redis_component)
            database = database_future.result()
            broker = broker_future.result()
        components = [database, broker, _pilot_worker_component(), _pilot_external_ai_component()]
        return ReadinessResponse(
            status="ready"
            if all(item.state == "READY" for item in components if item.required)
            else "not_ready",
            environment=environment,
            profile="pilot_operations",
            components=components,
        )

    external_ai = _local_external_ai_component()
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
            external_ai,
        ],
    )


def _local_external_ai_component() -> DependencyStatusResponse:
    """开发/测试环境也如实展示模型开关；健康检查始终不发送请求。"""
    pi_enabled = os.getenv("QA_CORE_PI_EXTERNAL_MODEL_ENABLED", "false").strip().lower() == "true"
    external_enabled = os.getenv("QA_CORE_EXTERNAL_AI_ENABLED", "false").strip().lower() == "true"
    if pi_enabled and external_enabled:
        return DependencyStatusResponse(
            name="external_ai",
            state="CONFIGURED_NOT_VERIFIED",
            required=False,
            reason="外部模型开关已开启；健康检查不会调用模型，实际可用性须由受控回合验证。",
        )
    return DependencyStatusResponse(
        name="external_ai",
        state="DISABLED_BY_POLICY",
        required=False,
        reason="测试和默认本地演示未启用外部 AI 调用。",
    )


def _pilot_redis_component() -> DependencyStatusResponse:
    """只读 PING 本机回环 Redis；连接与套接字等待遵守有限超时合同。"""
    redis_url = os.getenv("QA_CORE_REDIS_URL", "").strip()
    if not redis_url:
        return DependencyStatusResponse(
            name="redis",
            state="UNAVAILABLE",
            required=True,
            reason="Pilot 运行配置要求 Redis 作为导入队列；未配置 QA_CORE_REDIS_URL。",
        )
    settings = get_celery_reliability_settings()
    client: redis.Redis | None = None
    try:
        client = redis.Redis.from_url(
            redis_url,
            socket_connect_timeout=settings.redis_connect_timeout_seconds,
            socket_timeout=settings.redis_socket_timeout_seconds,
            retry=Retry(NoBackoff(), 0),
        )
        if client.ping() is not True:
            raise RuntimeError("redis ping failed")
    except Exception:
        return DependencyStatusResponse(
            name="redis",
            state="UNAVAILABLE",
            required=True,
            reason="Redis PING 失败（有限超时内），异步导入队列链路不可用。",
        )
    finally:
        if client is not None:
            client.close()
    return DependencyStatusResponse(
        name="redis",
        state="READY",
        required=True,
        reason="Redis PING 通过，导入队列链路可用。",
    )


def _pilot_external_ai_component() -> DependencyStatusResponse:
    """只读取外部模型门禁，不在健康检查中产生出站调用或费用。"""
    try:
        settings = get_mixed_model_settings()
    except RuntimeError:
        return DependencyStatusResponse(
            name="external_ai",
            state="DISABLED_BY_POLICY",
            required=False,
            reason="Pilot 未配置经批准的外部模型；默认不发送任何内容到外部 AI。",
        )
    if settings["MODEL_RUNTIME_MODE"] == "EXTERNAL_MODEL_APPROVED":
        return DependencyStatusResponse(
            name="external_ai",
            state="NOT_VERIFIED",
            required=False,
            reason="DeepSeek 受控配置已获批准；健康检查不发起外部调用，实际可用性由受控问答验收记录证明。",
        )
    return DependencyStatusResponse(
        name="external_ai",
        state="NOT_VERIFIED",
        required=False,
        reason="已配置本机模型；健康检查不调用模型，实际可用性尚未由本端探测证明。",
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
            if not _database_schema_is_current(connection):
                return DependencyStatusResponse(
                    name="database",
                    state="UNAVAILABLE",
                    required=True,
                    reason="Pilot 数据库尚未匹配当前应用迁移头；请先按备份与迁移流程升级。",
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
        reason="本机数据库、当前应用迁移头和活动管理员已通过只读检查。",
    )


@lru_cache(maxsize=1)
def _application_heads() -> tuple[str, ...]:
    return tuple(
        ScriptDirectory(str(Path(__file__).resolve().parents[1] / "migrations")).get_heads()
    )


def _database_schema_is_current(connection: Connection) -> bool:
    """认证兼容不代表导入、偏好和发布表已就绪；只接受唯一当前迁移头。"""
    expected = _application_heads()
    return (
        len(expected) == 1
        and MigrationContext.configure(connection).get_current_heads() == expected
    )


def _pilot_worker_component() -> DependencyStatusResponse:
    """根据私有最小心跳判断 Worker 是否近期 ready；不读取任务或业务数据。"""
    age_seconds = worker_heartbeat_age_seconds()
    if age_seconds is None:
        return DependencyStatusResponse(
            name="worker",
            state="NOT_VERIFIED",
            required=True,
            reason="尚未发现可验证的 Pilot Worker 心跳；Worker 未启动、刚重启或心跳文件不可读时均会如此显示。",
        )
    maximum_age = heartbeat_max_age_seconds()
    if age_seconds > maximum_age:
        return DependencyStatusResponse(
            name="worker",
            state="UNAVAILABLE",
            required=True,
            reason=f"Pilot Worker 心跳已超过 {maximum_age} 秒，无法证明其仍在消费导入队列。",
        )
    return DependencyStatusResponse(
        name="worker",
        state="READY",
        required=True,
        reason=f"Pilot Worker 最近 {age_seconds} 秒内已写入最小存活心跳；这不替代导入任务端到端验收。",
    )
