"""受控检查当前导入指标；仅在显式 Pilot 配置下发送 macOS 原生通知。"""

from __future__ import annotations

import json
import sys

from dotenv import load_dotenv

from app.alerting import (
    DiskUsageSnapshot,
    ImportAlertEvaluator,
    notification_channel_from_environment,
)
from app.import_admission import service_from_environment
from app.import_metrics import ImportMetricsService


def main() -> int:
    load_dotenv()
    channel = notification_channel_from_environment()
    if channel is None:
        print("告警未启用：QA_CORE_ALERTING_ENABLED 不是 true。")
        return 0

    admission = service_from_environment()
    if admission is None:
        print("告警未检查：正式导入任务数据库尚未配置。")
        return 0

    service, storage = admission
    alerts = ImportAlertEvaluator().evaluate(
        ImportMetricsService(service.engine).snapshot(),
        disk_usage=DiskUsageSnapshot.from_path(storage.private_root),
    )
    for alert in alerts:
        channel.send(alert)
    print(
        json.dumps(
            {
                "channel": "macos_notification",
                "alert_count": len(alerts),
                "rules": [alert.rule for alert in alerts],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
