# =============================================================================
# QA Core 模块说明：backend/app/alerting.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""本机单负责人告警：只传递受控规则与聚合状态。"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass

from app.import_metrics import ImportMetricsSnapshot

ALERT_CHANNEL_MACOS_NOTIFICATION = "macos_notification"
ALERT_RULE_IMPORT_FAILED = "IMPORT_FAILED"
ALERT_RULE_IMPORT_PENDING_STUCK = "IMPORT_PENDING_STUCK"
ALERT_RULE_PRIVATE_DISK_LOW = "PRIVATE_DISK_LOW"
RUNBOOK_IMPORT_FAILED = "RB-IMPORT-FAILED-V1"
RUNBOOK_IMPORT_PENDING_STUCK = "RB-IMPORT-PENDING-STUCK-V1"
RUNBOOK_PRIVATE_DISK_LOW = "RB-PRIVATE-DISK-LOW-V1"
PENDING_STUCK_THRESHOLD_SECONDS = 30 * 60
PRIVATE_DISK_FREE_PERCENT_THRESHOLD = 10.0


@dataclass(frozen=True)
class Alert:
    """可发送的最小告警，不包含任务、批次、文件或业务数据。"""

    rule: str
    runbook_id: str
    severity: str
    title: str
    message: str


class AlertDeliveryError(RuntimeError):
    """告警通道失败时的受控错误。"""


@dataclass(frozen=True)
class DiskUsageSnapshot:
    """私有运行区的容量聚合，不暴露实际路径或文件名。"""

    total_bytes: int
    free_bytes: int

    @classmethod
    def from_path(cls, private_root: str | os.PathLike[str]) -> "DiskUsageSnapshot":
        usage = shutil.disk_usage(private_root)
        return cls(total_bytes=usage.total, free_bytes=usage.free)

    @property
    def free_percent(self) -> float:
        if self.total_bytes <= 0 or self.free_bytes < 0:
            raise ValueError("DISK_USAGE_INVALID")
        return self.free_bytes / self.total_bytes * 100


class ImportAlertEvaluator:
    """只从导入聚合快照得出当前可支持的高价值告警。"""

    def evaluate(
        self,
        snapshot: ImportMetricsSnapshot,
        *,
        disk_usage: DiskUsageSnapshot | None = None,
    ) -> tuple[Alert, ...]:
        alerts: list[Alert] = []
        if snapshot.failed_task_count:
            alerts.append(
                Alert(
                    rule=ALERT_RULE_IMPORT_FAILED,
                    runbook_id=RUNBOOK_IMPORT_FAILED,
                    severity="P2",
                    title="优点智能AI辅助系统：导入失败",
                    message="发现失败的导入尝试。请在任务状态页查看受控失败环节和处理建议。",
                )
            )
        if (
            snapshot.queue_depth
            and snapshot.oldest_pending_seconds is not None
            and snapshot.oldest_pending_seconds >= PENDING_STUCK_THRESHOLD_SECONDS
        ):
            alerts.append(
                Alert(
                    rule=ALERT_RULE_IMPORT_PENDING_STUCK,
                    runbook_id=RUNBOOK_IMPORT_PENDING_STUCK,
                    severity="P2",
                    title="优点智能AI辅助系统：导入等待超时",
                    message="发现等待超过 30 分钟的导入任务。请检查本机 Worker、Redis 和任务状态。",
                )
            )
        if disk_usage is not None and disk_usage.free_percent < PRIVATE_DISK_FREE_PERCENT_THRESHOLD:
            alerts.append(
                Alert(
                    rule=ALERT_RULE_PRIVATE_DISK_LOW,
                    runbook_id=RUNBOOK_PRIVATE_DISK_LOW,
                    severity="P1",
                    title="优点智能AI辅助系统：私有运行区磁盘空间不足",
                    message="私有运行区可用磁盘空间低于 10%。请停止新的导入并按 Runbook 检查。",
                )
            )
        return tuple(alerts)


Runner = Callable[..., subprocess.CompletedProcess[str]]


class MacOSNotificationChannel:
    """通过系统原生通知提示唯一负责人；消息完全来自代码常量。"""

    def __init__(self, *, runner: Runner = subprocess.run) -> None:
        self._runner = runner

    def send(self, alert: Alert) -> None:
        script = (
            f"display notification {_apple_script_literal(alert.message)} "
            f"with title {_apple_script_literal(alert.title)} "
            f"subtitle {_apple_script_literal(f'{alert.severity} · {alert.rule}')}"
        )
        try:
            result = self._runner(
                ["/usr/bin/osascript", "-e", script],
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise AlertDeliveryError("MACOS_NOTIFICATION_UNAVAILABLE") from error
        if result.returncode != 0:
            raise AlertDeliveryError("MACOS_NOTIFICATION_FAILED")


def notification_channel_from_environment() -> MacOSNotificationChannel | None:
    """仅在显式 Pilot 开启时返回真实本机通道，默认绝不弹窗。"""

    if os.getenv("QA_CORE_ALERTING_ENABLED", "false").strip().lower() != "true":
        return None
    if os.getenv("QA_CORE_ENV", "").strip().lower() != "pilot":
        raise RuntimeError("ALERTING_REQUIRES_PILOT")
    if os.getenv("QA_CORE_TESTING", "false").strip().lower() == "true":
        raise RuntimeError("ALERTING_FORBIDDEN_IN_TEST")
    channel = os.getenv("QA_CORE_ALERT_CHANNEL", "").strip().lower()
    if channel != ALERT_CHANNEL_MACOS_NOTIFICATION:
        raise RuntimeError("ALERT_CHANNEL_NOT_CONFIGURED")
    return MacOSNotificationChannel()


def _apple_script_literal(value: str) -> str:
    """以 AppleScript 字符串字面量传递受控常量，避免脚本注入。"""

    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'
