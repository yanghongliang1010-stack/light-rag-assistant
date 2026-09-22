# =============================================================================
# QA Core 模块说明：backend/tests/test_worker_heartbeat.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Worker 最小心跳不泄露业务数据且能被只读就绪检查使用。"""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from app.readiness import _pilot_worker_component
from app.worker_heartbeat import read_worker_heartbeat, write_worker_heartbeat


class WorkerHeartbeatTests(unittest.TestCase):
    def test_fresh_heartbeat_makes_worker_ready(self) -> None:
        now = datetime(2026, 9, 9, 12, tzinfo=UTC)
        with tempfile.TemporaryDirectory() as directory:
            heartbeat_path = Path(directory) / "heartbeat.json"
            with patch.dict(
                os.environ,
                {
                    "QA_CORE_ENV": "pilot",
                    "QA_CORE_WORKER_HEARTBEAT_FILE": str(heartbeat_path),
                    "QA_CORE_WORKER_HEARTBEAT_MAX_AGE_SECONDS": "90",
                },
                clear=True,
            ):
                self.assertTrue(write_worker_heartbeat(now=now))
            with patch("app.readiness.worker_heartbeat_age_seconds", return_value=12):
                component = _pilot_worker_component()
        self.assertEqual(component.state, "READY")
        self.assertFalse(component.required)

    def test_missing_or_stale_heartbeat_is_not_a_false_ready(self) -> None:
        with patch("app.readiness.worker_heartbeat_age_seconds", return_value=None):
            missing = _pilot_worker_component()
        with (
            patch("app.readiness.worker_heartbeat_age_seconds", return_value=91),
            patch("app.readiness.heartbeat_max_age_seconds", return_value=90),
        ):
            stale = _pilot_worker_component()
        self.assertEqual(missing.state, "NOT_VERIFIED")
        self.assertEqual(stale.state, "UNAVAILABLE")

    def test_malformed_or_future_heartbeat_is_not_accepted(self) -> None:
        now = datetime(2026, 9, 9, 12, tzinfo=UTC)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "heartbeat.json"
            path.write_text('{"heartbeat_at":"invalid","pid":1}', encoding="utf-8")
            self.assertIsNone(read_worker_heartbeat(now=now, path=path))
            path.write_text(
                '{"heartbeat_at":"2026-09-09T12:01:00+00:00","pid":1}',
                encoding="utf-8",
            )
            self.assertIsNone(read_worker_heartbeat(now=now, path=path))
