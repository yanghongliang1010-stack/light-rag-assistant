# =============================================================================
# QA Core 模块说明：backend/tests/test_alerting.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
from __future__ import annotations

import os
import subprocess
import unittest
from datetime import UTC, datetime
from unittest.mock import patch

from app.alerting import (
    ALERT_RULE_IMPORT_FAILED,
    ALERT_RULE_IMPORT_PENDING_STUCK,
    ALERT_RULE_PRIVATE_DISK_LOW,
    PENDING_STUCK_THRESHOLD_SECONDS,
    RUNBOOK_IMPORT_FAILED,
    RUNBOOK_IMPORT_PENDING_STUCK,
    RUNBOOK_PRIVATE_DISK_LOW,
    Alert,
    AlertDeliveryError,
    DiskUsageSnapshot,
    ImportAlertEvaluator,
    MacOSNotificationChannel,
    notification_channel_from_environment,
)
from app.import_metrics import ImportMetricsSnapshot


def import_snapshot(**changes: object) -> ImportMetricsSnapshot:
    values: dict[str, object] = {
        "observed_at": datetime(2026, 8, 24, tzinfo=UTC),
        "completed_task_count": 0,
        "failed_task_count": 0,
        "terminal_task_count": 0,
        "success_rate": 0.0,
        "failure_rate": 0.0,
        "queue_depth": 0,
        "active_task_count": 0,
        "oldest_pending_seconds": None,
        "state_counts": {},
    }
    values.update(changes)
    return ImportMetricsSnapshot(**values)  # type: ignore[arg-type]


class ImportAlertEvaluatorTests(unittest.TestCase):
    def test_returns_no_alert_for_empty_or_known_non_failure_metrics(self) -> None:
        self.assertEqual(ImportAlertEvaluator().evaluate(import_snapshot()), ())

    def test_returns_failed_and_stuck_alerts_from_aggregate_metrics_only(self) -> None:
        alerts = ImportAlertEvaluator().evaluate(
            import_snapshot(
                failed_task_count=1,
                queue_depth=2,
                oldest_pending_seconds=PENDING_STUCK_THRESHOLD_SECONDS,
            )
        )

        self.assertEqual(
            [alert.rule for alert in alerts],
            [ALERT_RULE_IMPORT_FAILED, ALERT_RULE_IMPORT_PENDING_STUCK],
        )
        self.assertEqual(
            [alert.runbook_id for alert in alerts],
            [RUNBOOK_IMPORT_FAILED, RUNBOOK_IMPORT_PENDING_STUCK],
        )
        self.assertTrue(all("任务 ID" not in alert.message for alert in alerts))

    def test_low_private_disk_alert_uses_only_capacity_aggregate_and_runbook(self) -> None:
        alerts = ImportAlertEvaluator().evaluate(
            import_snapshot(),
            disk_usage=DiskUsageSnapshot(total_bytes=1_000, free_bytes=99),
        )

        self.assertEqual([alert.rule for alert in alerts], [ALERT_RULE_PRIVATE_DISK_LOW])
        self.assertEqual(alerts[0].runbook_id, RUNBOOK_PRIVATE_DISK_LOW)
        self.assertEqual(alerts[0].severity, "P1")
        self.assertNotIn("/", alerts[0].message)

    def test_healthy_private_disk_does_not_alert(self) -> None:
        alerts = ImportAlertEvaluator().evaluate(
            import_snapshot(),
            disk_usage=DiskUsageSnapshot(total_bytes=1_000, free_bytes=100),
        )
        self.assertEqual(alerts, ())


class MacOSNotificationChannelTests(unittest.TestCase):
    def test_sends_only_controlled_notification_metadata(self) -> None:
        calls: list[tuple[object, ...]] = []

        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            calls.append(args)
            return subprocess.CompletedProcess(args[0], 0, "", "")  # type: ignore[arg-type]

        MacOSNotificationChannel(runner=runner).send(
            Alert(
                "IMPORT_FAILED",
                "RB-IMPORT-FAILED-V1",
                "P2",
                "优点智能AI辅助系统：导入失败",
                "请查看受控处理建议。",
            )
        )

        command = calls[0][0]
        self.assertEqual(command[0], "/usr/bin/osascript")  # type: ignore[index]
        self.assertIn("IMPORT_FAILED", command[2])  # type: ignore[index]
        self.assertNotIn("task_id", command[2])  # type: ignore[index]

    def test_maps_delivery_failure_to_controlled_error(self) -> None:
        def runner(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(args[0], 1, "", "failed")  # type: ignore[arg-type]

        with self.assertRaisesRegex(AlertDeliveryError, "MACOS_NOTIFICATION_FAILED"):
            MacOSNotificationChannel(runner=runner).send(
                Alert("IMPORT_FAILED", "RB-IMPORT-FAILED-V1", "P2", "标题", "消息")
            )


class AlertConfigurationTests(unittest.TestCase):
    def test_defaults_to_disabled_and_rejects_non_pilot_enablement(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(notification_channel_from_environment())
        with patch.dict(
            os.environ,
            {"QA_CORE_ALERTING_ENABLED": "true", "QA_CORE_ALERT_CHANNEL": "macos_notification"},
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "ALERTING_REQUIRES_PILOT"):
                notification_channel_from_environment()

    def test_accepts_only_explicit_pilot_macos_channel(self) -> None:
        with patch.dict(
            os.environ,
            {
                "QA_CORE_ALERTING_ENABLED": "true",
                "QA_CORE_ALERT_CHANNEL": "macos_notification",
                "QA_CORE_ENV": "pilot",
                "QA_CORE_TESTING": "false",
            },
            clear=True,
        ):
            self.assertIsInstance(notification_channel_from_environment(), MacOSNotificationChannel)
