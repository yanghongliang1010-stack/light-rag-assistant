# QA Core 阶段 8 公开合成故障演练合同

> 状态：`implemented-synthetic-verified`
>
> 确认日期：2026-08-24

本文件定义本阶段可重复的公开合成故障演练。它们检验故障边界与恢复动作，不启动真实 Redis、Celery Worker、模型、百炼、PostgreSQL 或 macOS 通知，也不读取真实业务数据。

| 场景 | 合成注入点 | 预期安全结果 | 自动证据 |
| --- | --- | --- | --- |
| Redis 不可用 | Celery `send_task` 抛出连接失败 | 已登记任务/恢复任务保持`pending`；只保留原`task_id`，不新建批次 | `tests.test_import_admission`、`tests.test_ingestion_worker` |
| Worker 中断 | `SoftTimeLimitExceeded` | 本尝试标记`WORKER_TIME_LIMIT_EXCEEDED`，按既有上限创建一个新的`pending`恢复尝试 | `tests.test_ingestion_worker` |
| 模型超时 | 两次 `urlopen` 超时替身 | 仅尝试一次有限重试，随后返回有来源的检索式兜底；不生成猜测结论或切换提供商 | `tests.test_chat` |
| 错误文件 | 公开合成 CSV 含禁止敏感列 | 文件进入隔离状态，创建受控失败报告；聚合触发`IMPORT_FAILED`，通知不含文件内容 | `tests.test_ingestion_worker` |
| 私有运行区磁盘不足 | 容量快照低于 10% | 触发 P1 `PRIVATE_DISK_LOW`与`RB-PRIVATE-DISK-LOW-V1`；消息不含路径或容量值 | `tests.test_alerting` |

这些演练只达到 Gate 2：自动测试通过。真实依赖断开、操作系统杀进程、真实磁盘占满、真实 macOS 通知、浏览器流程和真实数据恢复均未执行，不能据此声称 Pilot 环境可用或告警已实际送达。
