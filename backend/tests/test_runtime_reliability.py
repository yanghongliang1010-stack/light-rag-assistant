# =============================================================================
# QA Core 模块说明：backend/tests/test_runtime_reliability.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""有限超时与重试配置的公开合成回归。"""

from __future__ import annotations

import os
import unittest
from unittest import mock

from app.runtime_reliability import (
    configure_celery_reliability,
    create_runtime_engine,
    get_celery_reliability_settings,
    get_database_reliability_settings,
)
from celery import Celery


class DatabaseReliabilityTests(unittest.TestCase):
    def test_postgresql_engine_receives_finite_connect_statement_and_pool_timeouts(self) -> None:
        environment = {
            "QA_CORE_DATABASE_CONNECT_TIMEOUT_SECONDS": "4",
            "QA_CORE_DATABASE_STATEMENT_TIMEOUT_MILLISECONDS": "12000",
            "QA_CORE_DATABASE_POOL_TIMEOUT_SECONDS": "6",
        }
        with (
            mock.patch.dict(os.environ, environment, clear=True),
            mock.patch("app.runtime_reliability.load_dotenv"),
            mock.patch("app.runtime_reliability.create_engine") as create_engine,
        ):
            create_runtime_engine("postgresql+psycopg://user:secret@127.0.0.1/qa_core")

        self.assertEqual(
            create_engine.call_args.kwargs,
            {
                "pool_pre_ping": True,
                "pool_timeout": 6,
                "connect_args": {
                    "connect_timeout": 4,
                    "options": "-c statement_timeout=12000",
                },
            },
        )

    def test_sqlite_fixture_does_not_receive_postgresql_only_arguments(self) -> None:
        with (
            mock.patch.dict(os.environ, {}, clear=True),
            mock.patch("app.runtime_reliability.load_dotenv"),
            mock.patch("app.runtime_reliability.create_engine") as create_engine,
        ):
            create_runtime_engine("sqlite://")

        self.assertEqual(create_engine.call_args.args, ("sqlite://",))
        self.assertEqual(create_engine.call_args.kwargs, {})

    def test_database_timeout_bounds_are_enforced(self) -> None:
        with (
            mock.patch.dict(
                os.environ,
                {"QA_CORE_DATABASE_CONNECT_TIMEOUT_SECONDS": "0"},
                clear=True,
            ),
            mock.patch("app.runtime_reliability.load_dotenv"),
            self.assertRaisesRegex(RuntimeError, "QA_CORE_DATABASE_CONNECT_TIMEOUT_SECONDS"),
        ):
            get_database_reliability_settings()


class CeleryReliabilityTests(unittest.TestCase):
    def test_celery_has_finite_redis_retry_and_worker_time_limits(self) -> None:
        environment = {
            "QA_CORE_REDIS_CONNECT_TIMEOUT_SECONDS": "2",
            "QA_CORE_REDIS_SOCKET_TIMEOUT_SECONDS": "4",
            "QA_CORE_REDIS_BROKER_MAX_RETRIES": "1",
            "QA_CORE_REDIS_PUBLISH_MAX_RETRIES": "1",
            "QA_CORE_WORKER_SOFT_TIME_LIMIT_SECONDS": "120",
            "QA_CORE_WORKER_TIME_LIMIT_SECONDS": "180",
        }
        celery = Celery("synthetic-reliability")
        with (
            mock.patch.dict(os.environ, environment, clear=True),
            mock.patch("app.runtime_reliability.load_dotenv"),
        ):
            configure_celery_reliability(celery)

        self.assertEqual(celery.conf.broker_connection_timeout, 2.0)
        self.assertFalse(celery.conf.broker_connection_retry)
        self.assertFalse(celery.conf.broker_connection_retry_on_startup)
        self.assertEqual(celery.conf.broker_connection_max_retries, 1)
        self.assertEqual(celery.conf.broker_transport_options["socket_timeout"], 4.0)
        self.assertEqual(celery.conf.task_publish_retry_policy["max_retries"], 1)
        self.assertEqual(celery.conf.task_soft_time_limit, 120)
        self.assertEqual(celery.conf.task_time_limit, 180)
        self.assertTrue(celery.conf.task_acks_late)
        self.assertTrue(celery.conf.task_reject_on_worker_lost)

    def test_worker_hard_limit_must_exceed_soft_limit(self) -> None:
        environment = {
            "QA_CORE_WORKER_SOFT_TIME_LIMIT_SECONDS": "120",
            "QA_CORE_WORKER_TIME_LIMIT_SECONDS": "120",
        }
        with (
            mock.patch.dict(os.environ, environment, clear=True),
            mock.patch("app.runtime_reliability.load_dotenv"),
            self.assertRaisesRegex(RuntimeError, "必须大于软超时"),
        ):
            get_celery_reliability_settings()
