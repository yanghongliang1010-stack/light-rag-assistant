"""区分进程存活与当前范围内依赖就绪状态，不建立任何外部连接。"""

from __future__ import annotations

import os

from app.schemas import DependencyStatusResponse, LivenessResponse, ReadinessResponse

SERVICE_NAME = "nes-ai-qa-core"
SERVICE_VERSION = "1.1.0"
SUPPORTED_ENVIRONMENTS = frozenset({"dev", "test", "pilot"})


def liveness() -> LivenessResponse:
    """只证明当前 Python 进程可以执行健康处理器。"""
    return LivenessResponse(status="ok", service=SERVICE_NAME, version=SERVICE_VERSION)


def readiness() -> ReadinessResponse:
    """报告当前环境可用范围，且绝不连接数据库、Redis、Worker 或外部 AI。"""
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
        return ReadinessResponse(
            status="not_ready",
            environment=environment,
            profile="formal_pilot",
            components=[
                DependencyStatusResponse(
                    name="database",
                    state="NOT_IMPLEMENTED",
                    required=True,
                    reason="正式 PostgreSQL 连接、迁移和事实查询尚未实现。",
                ),
                DependencyStatusResponse(
                    name="redis",
                    state="NOT_IMPLEMENTED",
                    required=False,
                    reason="Redis broker/cache 尚未实现或启用。",
                ),
                DependencyStatusResponse(
                    name="worker",
                    state="NOT_IMPLEMENTED",
                    required=False,
                    reason="Celery Worker 和异步导入尚未实现或启用。",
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
