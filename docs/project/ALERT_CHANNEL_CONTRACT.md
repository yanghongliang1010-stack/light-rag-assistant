# QA Core 本机告警通道合同

> 状态：`0.2-implemented-synthetic-verified`
>
> 确认日期：2026-08-24
>
> 适用范围：单负责人 Mac、本机 Pilot；公开演示和测试环境保持关闭

## 1. 选择结果

第一版告警通道固定为 **macOS 原生通知**（`macos_notification`）。它直接提示唯一负责人，不接入邮件、短信、企业微信、钉钉、Slack、PagerDuty 或任何第三方账号，因此不会向外发送业务信息。

通道默认关闭。只有本机`.env`同时满足以下条件时，受控检查命令才允许调用`/usr/bin/osascript`：

```env
QA_CORE_ENV=pilot
QA_CORE_TESTING=false
QA_CORE_ALERTING_ENABLED=true
QA_CORE_ALERT_CHANNEL=macos_notification
```

`dev`、`test`、未知通道或未显式开启均拒绝发送。测试以替身验证通道，绝不弹出真实系统通知。

## 2. 当前已实现的高价值规则

| 规则 | 触发条件 | 严重级别 | 通知内容 | 当前限制 |
| --- | --- | --- | --- | --- |
| `IMPORT_FAILED` | 导入聚合中`failed_task_count >= 1` | P2 | 固定中文提示负责人到任务状态页查看受控失败环节与建议 | 绑定`RB-IMPORT-FAILED-V1`；当前是聚合快照，尚未实现去重、确认或恢复状态。 |
| `IMPORT_PENDING_STUCK` | `queue_depth >= 1`且最老`pending`等待至少 30 分钟 | P2 | 固定中文提示检查本机 Worker、Redis 和任务状态 | 绑定`RB-IMPORT-PENDING-STUCK-V1`；`pending`是任务数据库等待代理，不代表 Redis broker。 |
| `PRIVATE_DISK_LOW` | 私有运行区可用空间低于 10% | P1 | 固定中文提示停止新的导入并按 Runbook 检查 | 绑定`RB-PRIVATE-DISK-LOW-V1`；只读取容量聚合，不发送真实路径、文件或容量数值。 |

导入规则输入只来自`ImportMetricsService`的安全聚合；磁盘规则只读取私有运行区所在卷的总容量与可用容量，不记录或发送路径。通知和标准输出不包含任务/批次 ID、文件、路径、业务事实、原始错误、问题、答案、密钥或连接串。

## 3. 运行方式与未实现边界

受控命令为：

```bash
.venv/bin/python -m scripts.check_alerts
```

未启用时它只打印“告警未启用”并以成功状态退出；导入数据库未配置时只打印受控原因，不发送通知。启用后每次检查会对当前命中的规则各发送一条本机通知，并打印规则名和数量的安全摘要。

本任务不安装或加载 LaunchAgent，不常驻轮询，不自动启动服务，不创建告警状态存储，也不发送测试通知。因此它不是持续监控。三条规则的负责人、处理动作和恢复确认已绑定在 [ALERT_RUNBOOKS.md](ALERT_RUNBOOKS.md)；告警去重和`open/acknowledged/resolved`状态仍未实现。API 5xx 的 10 分钟窗口、数据库/Redis/Worker 健康和安全边界规则仍需先具备可验证的数据来源后才能启用。
