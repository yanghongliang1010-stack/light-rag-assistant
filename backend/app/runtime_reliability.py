# =============================================================================
# QA Core 模块说明：backend/app/runtime_reliability.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""数据库、Redis 与 Worker 的有限等待配置。

本模块只构造本机运行参数，不建立连接、不启动 Celery，也不会读取私有数据。
"""

from __future__ import annotations

from dataclasses import dataclass

from celery import Celery
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import make_url

from app.settings import _bounded_float, _bounded_int, load_dotenv


@dataclass(frozen=True)
class DatabaseReliabilitySettings:
    connect_timeout_seconds: int
    statement_timeout_milliseconds: int
    pool_timeout_seconds: int


@dataclass(frozen=True)
class CeleryReliabilitySettings:
    redis_connect_timeout_seconds: float
    redis_socket_timeout_seconds: float
    broker_max_retries: int
    publish_max_retries: int
    task_soft_time_limit_seconds: int
    task_time_limit_seconds: int


def get_database_reliability_settings() -> DatabaseReliabilitySettings:
    """读取 PostgreSQL 连接、语句和连接池等待上限。"""
    load_dotenv()
    return DatabaseReliabilitySettings(
        connect_timeout_seconds=_bounded_int(
            "QA_CORE_DATABASE_CONNECT_TIMEOUT_SECONDS", default=5, minimum=1, maximum=30
        ),
        statement_timeout_milliseconds=_bounded_int(
            "QA_CORE_DATABASE_STATEMENT_TIMEOUT_MILLISECONDS",
            default=15_000,
            minimum=1_000,
            maximum=120_000,
        ),
        pool_timeout_seconds=_bounded_int(
            "QA_CORE_DATABASE_POOL_TIMEOUT_SECONDS", default=5, minimum=1, maximum=30
        ),
    )


def create_runtime_engine(database_url: str) -> Engine:
    """为正式 PostgreSQL 施加有限连接、语句及连接池等待。

    SQLite 仅用于公开合成测试/迁移夹具，不接受 PostgreSQL 专属参数，避免伪造
    真实数据库行为。
    """
    settings = get_database_reliability_settings()
    url = make_url(database_url)
    if not url.drivername.startswith("postgresql"):
        return create_engine(database_url)
    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_timeout=settings.pool_timeout_seconds,
        connect_args={
            "connect_timeout": settings.connect_timeout_seconds,
            "options": f"-c statement_timeout={settings.statement_timeout_milliseconds}",
        },
    )


def get_celery_reliability_settings() -> CeleryReliabilitySettings:
    """读取 Redis 连接和 Worker 的有限重试/执行上限。"""
    load_dotenv()
    soft_limit = _bounded_int(
        "QA_CORE_WORKER_SOFT_TIME_LIMIT_SECONDS", default=900, minimum=60, maximum=3_600
    )
    hard_limit = _bounded_int(
        "QA_CORE_WORKER_TIME_LIMIT_SECONDS", default=960, minimum=61, maximum=3_660
    )
    if hard_limit <= soft_limit:
        raise RuntimeError("QA_CORE_WORKER_TIME_LIMIT_SECONDS 必须大于软超时。")
    return CeleryReliabilitySettings(
        redis_connect_timeout_seconds=_bounded_float(
            "QA_CORE_REDIS_CONNECT_TIMEOUT_SECONDS", default=3.0, minimum=0.5, maximum=15.0
        ),
        redis_socket_timeout_seconds=_bounded_float(
            "QA_CORE_REDIS_SOCKET_TIMEOUT_SECONDS", default=5.0, minimum=0.5, maximum=30.0
        ),
        broker_max_retries=_bounded_int(
            "QA_CORE_REDIS_BROKER_MAX_RETRIES", default=1, minimum=0, maximum=3
        ),
        publish_max_retries=_bounded_int(
            "QA_CORE_REDIS_PUBLISH_MAX_RETRIES", default=1, minimum=0, maximum=3
        ),
        task_soft_time_limit_seconds=soft_limit,
        task_time_limit_seconds=hard_limit,
    )


def configure_celery_reliability(celery: Celery) -> None:
    """把有限 Redis 重试与 Worker 时间上限应用到一个 Celery 实例。"""
    settings = get_celery_reliability_settings()
    celery.conf.update(
        broker_connection_timeout=settings.redis_connect_timeout_seconds,
        broker_connection_retry=False,
        broker_connection_retry_on_startup=False,
        broker_connection_max_retries=settings.broker_max_retries,
        broker_transport_options={
            "socket_connect_timeout": settings.redis_connect_timeout_seconds,
            "socket_timeout": settings.redis_socket_timeout_seconds,
            "retry_on_timeout": False,
            "max_retries": settings.broker_max_retries,
        },
        task_publish_retry=True,
        task_publish_retry_policy={
            "max_retries": settings.publish_max_retries,
            "interval_start": 0,
            "interval_step": 0.2,
            "interval_max": 0.5,
        },
        task_soft_time_limit=settings.task_soft_time_limit_seconds,
        task_time_limit=settings.task_time_limit_seconds,
        task_acks_late=True,
        task_reject_on_worker_lost=True,
    )
