# QA Core 有限超时与重试合同

> 状态：`implemented-synthetic-verified`
>
> 确认日期：2026-08-24

本合同只规定依赖等待的上限和失败后的安全边界；它不表示已连接 PostgreSQL、Redis、Celery Worker、本地模型、外部模型或百炼。

## 1. 配置与上限

| 依赖 | 配置 | 默认值 | 有限行为 |
| --- | --- | ---: | --- |
| PostgreSQL | `QA_CORE_DATABASE_CONNECT_TIMEOUT_SECONDS` | 5 秒 | 新建连接最多等待 5 秒 |
| PostgreSQL | `QA_CORE_DATABASE_STATEMENT_TIMEOUT_MILLISECONDS` | 15,000 毫秒 | 每个 PostgreSQL 会话语句最多执行 15 秒 |
| PostgreSQL | `QA_CORE_DATABASE_POOL_TIMEOUT_SECONDS` | 5 秒 | 从连接池取连接最多等待 5 秒；连接前先检查有效性 |
| Redis broker | `QA_CORE_REDIS_CONNECT_TIMEOUT_SECONDS` / `QA_CORE_REDIS_SOCKET_TIMEOUT_SECONDS` | 3 / 5 秒 | 连接与读写均有上限 |
| Redis broker | `QA_CORE_REDIS_BROKER_MAX_RETRIES` | 1 | 启动时不无限重连；broker 连接最多重试一次 |
| 投递 | `QA_CORE_REDIS_PUBLISH_MAX_RETRIES` | 1 | 单次消息发布至多补试一次；任务参数仍只允许内部 `task_id` |
| Worker | `QA_CORE_WORKER_SOFT_TIME_LIMIT_SECONDS` / `QA_CORE_WORKER_TIME_LIMIT_SECONDS` | 900 / 960 秒 | 硬超时必须大于软超时；Worker 丢失时消息允许按既有幂等规则重新领取 |
| 通用模型 | `LLM_TIMEOUT_SECONDS` / `LLM_MAX_RETRIES` | 30 秒 / 1 次 | 只对 429、5xx、网络或超时进行有限重试；不会切换到未批准的提供商 |
| 百炼 Embedding/Rerank | `BAILIAN_TIMEOUT_SECONDS` / `BAILIAN_MAX_RETRIES` | 20 秒 / 1 次 | 已有客户端对 429、5xx、网络或超时有限重试；证书错误不重试 |

环境变量都有严格范围校验，非法值会在建立依赖前拒绝配置。数据库专属参数只应用于 PostgreSQL；公开合成 SQLite 夹具不伪造 PostgreSQL 会话行为。

## 2. 失败后的固定处理

- PostgreSQL 超时：不以缓存替代正式事实；调用方必须返回受控依赖不可用结果，不能发布或写入半成品。
- Redis 或投递超时：已写入数据库的导入任务保持 `pending`；恢复后只能重投原 `task_id`，不能新建批次。
- Worker 达到硬超时或中断：使用既有 Checkpoint、幂等键和尝试上限决定恢复；不能在 Web 请求线程继续处理。
- 模型或百炼检索超时：不产生猜测结论。混合分析只返回此前已取得的结构化/授权检索证据；百炼检索按既有合同降级到本地 TF-IDF。

当前的导入业务恢复仍最多创建三次数据库尝试（初始尝试加两次恢复），与 Redis 的发布重试分开计算，避免把 broker 临时失败误当成需要重新导入。

## 3. 自动验证边界

公开合成回归覆盖 PostgreSQL 配置参数、SQLite 隔离、Redis/Celery 有限配置、软硬超时关系、模型配置范围和一次网络失败后的模型重试。没有建立真实 PostgreSQL/Redis 连接、启动 Worker、调用模型/百炼或读取真实数据，因此证据等级为 Gate 2 自动验证。
