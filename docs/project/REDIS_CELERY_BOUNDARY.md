# QA Core Redis 与 Celery 长任务边界

> 状态：`0.1-confirmed`（设计合同；未安装 Redis/Celery、未创建 Worker、未投递消息）
>
> 确认日期：2026-08-23
>
> 适用范围：当前 Mac、本机单负责人、一个业务单元的第一版试运行

## 1. 决策

第一版选定 **Redis 作为 Celery 的本机消息代理（broker）**，选定 **Celery Worker** 执行耗时导入。二者不替代 PostgreSQL：导入任务状态、Checkpoint、失败码、候选版本和发布结果均以数据库记录为唯一事实来源。

第一版只定义一个业务长任务：`INGEST_AND_PUBLISH`。它覆盖同一批次内的文件校验、字段映射、脱敏确认、候选版本处理、去重、对账、已授权文档的本地解析/索引，以及原子发布。没有授权文档时，任务仍完成索引“不适用”的受控检查。

这样做的原因是：导入可能读取大文件、执行核对和建立索引，不能占住浏览器请求；但当前只有一个负责人、一个本机业务单元，不需要多队列、工作流编排、分布式调度或单独的文档维护任务。

## 2. Redis 与 Celery 的职责

| 组件 | 第一版负责 | 明确不负责 |
| --- | --- | --- |
| Redis | Celery broker 暂存待投递/待领取消息；按缓存合同保存受限版本化只读结果 | 任务唯一账本、任务状态、业务事实、文件正文、索引正文、密钥、Cookie 和前端进度来源 |
| Celery | 领取一个`task_id`，调用导入应用服务，按既定状态机和恢复合同推进 | 决定数据版本可见性、绕过数据库约束、存储结果正文、直接处理浏览器请求、运行普通问答 |
| PostgreSQL（后续实现） | 保存批次、任务尝试、Checkpoint、候选/发布版本和受控错误摘要 | 充当队列 broker 或存放原始文件 |
| FastAPI（后续实现） | 在批次/任务事务提交后请求投递；查询数据库向页面返回任务状态 | 在请求线程中解析大文件、索引、重试或发布业务版本 |

Redis 的版本化只读缓存职责已在 [CACHE_CONTRACT.md](CACHE_CONTRACT.md) 定义；它使用独立客户端配置，不能影响本文件的 broker 消息边界或数据库事实来源。

## 3. 任务清单与队列路由

| 项目 | 决定 |
| --- | --- |
| Celery 任务名 | `qa_core.ingest_and_publish` |
| 业务任务类型 | `INGEST_AND_PUBLISH`（与`import_task.task_type`一致） |
| 专用队列 | `qa_core.ingestion` |
| 调用参数 | 仅一个`task_id`（UUID 字符串） |
| Worker 并发 | 第一版固定为 1；先保证可追溯与恢复，再依据真实测量决定是否并行 |
| 预取 | 第一版为 1；Worker 不预先占有多个未开始的导入 |
| 结果后端 | 不启用 Celery result backend；页面只读 PostgreSQL 的`import_task`与 Checkpoint 摘要 |
| 定时任务 | 不启用 Celery Beat；不做自动巡检、自动补投或定时索引 |
| 监控面板 | 不启用 Flower；日志、指标和告警遵循 [OBSERVABILITY_CONTRACT.md](OBSERVABILITY_CONTRACT.md) |

只有专用队列可接收该任务。未登记的任务名、默认队列或携带额外业务参数的消息必须被拒绝或隔离，不能被 Worker 当作导入任务执行。

## 4. 从上传到完成的接口边界

```mermaid
sequenceDiagram
    participant Web as 浏览器
    participant API as FastAPI
    participant DB as PostgreSQL
    participant R as Redis broker
    participant W as Celery Worker

    Web->>API: 上传受控文件
    API->>DB: 原子登记 batch/file/task(pending)
    DB-->>API: 已提交 task_id
    API->>R: 仅投递 task_id
    API-->>Web: 返回已接收和 task_id
    R->>W: 投递 task_id
    W->>DB: 条件领取并读取任务/Checkpoint
    W->>DB: 校验、处理、索引、发布或失败摘要
    W-->>R: 确认消息
    Web->>API: 查询任务状态
    API->>DB: 读取任务与 Checkpoint 摘要
    DB-->>API: 受控状态
    API-->>Web: 显示进度/失败类别
```

1. API 先在数据库原子写入`import_batch`、`import_file`和`import_task(state=pending)`；原始文件只进入私有文件区。
2. 数据库提交成功后，API 才向 Celery 投递`task_id`。如果 Redis 不可用，任务保持`pending`，页面只能显示“已接收，等待投递”；不得伪称任务已开始或已完成。
3. Worker 收到消息后，先以`task_id`从数据库条件领取任务，再读取私有文件。消息中不包含文件路径、文件名、SHA、批次清单、业务行、用户信息或密钥。
4. Worker 必须遵守 [IMPORT_TASK_STATE_MACHINE.md](IMPORT_TASK_STATE_MACHINE.md) 和 [IMPORT_RECOVERY_CONTRACT.md](IMPORT_RECOVERY_CONTRACT.md)：数据库 Checkpoint 而非 Celery 返回值决定能否继续、是否发布和是否需要新尝试。
5. 页面/API 只查询数据库，不读取 Redis/Celery 的队列长度、任务结果或异常文本来展示业务状态。

## 5. 重投递、确认与失败边界

第一版实现时采用“**消息至少一次送达，业务效果至多一次**”的边界：Celery 可因 Worker 丢失或 broker 重连而再次投递同一`task_id`，但 Worker 必须先通过数据库状态、活跃尝试约束、幂等键和 Checkpoint 判断是否可领取或直接返回既有结果。

| 情形 | Celery/Redis 可以做什么 | 数据库与业务规则必须做什么 |
| --- | --- | --- |
| 同一消息重复送达 | 再次把相同`task_id`交给 Worker | 条件领取只允许一个有效推进者；其余读取当前状态或完成结果，不重复写入 |
| Worker 在正常业务失败后返回 | 确认该次消息，避免把普通数据错误无限重投 | 将该尝试标为`failed`，保留受控失败码；是否恢复由恢复合同创建新尝试 |
| Worker 进程丢失 | 未确认消息可被再次送达 | 不依赖内存或 Celery 结果；由任务状态、Checkpoint 和后续故障处理决定继续/失败/恢复 |
| Redis 不可用 | 不接受或暂时无法投递新消息 | 已提交批次仍保持`pending`，不改变已发布版本；重投同一`task_id`不创建新批次/新尝试 |
| 已完成任务再次送达 | 可以再次唤起 Worker | 发现`PUBLICATION_COMMITTED`后返回既有结果，绝不二次发布 |

实现配置必须体现以下意图：Worker 在业务完成前不把消息当作成功处理；正常业务失败不启用 Celery `autoretry`；恢复以数据库中新建的`attempt_no + 1`为准，而不是让 Celery 在幕后反复执行旧失败任务。具体 broker 可用性、Worker 心跳、卡住任务检测、告警和人工处理人留待“依赖失败矩阵”与“日志/指标/告警”任务定义。

## 6. 不进入 Celery 的工作

以下工作必须保持同步或交给后续专门设计，不能因为“看起来也耗时”而在本任务中塞进队列：

- 登录、退出、会话校验、权限判断、上传请求接收和任务状态查询；
- 普通问答、结构化指标计算、RAG 检索、追问/拒答、反馈提交和短期 Memory；
- 退款、库存、订单、支付或其他业务写操作（第一版本来就不提供）；
- 模型调用、Embedding/Rerank、邮件/通知、备份、清理、批量重算和定时巡检；缓存刷新只允许按 [CACHE_CONTRACT.md](CACHE_CONTRACT.md) 在发布后做提交后清理；
- 任何需要外部网络、云端模型或第三方服务的工作。当前 DataCo 本机模式仍明确禁用这些路径。

后续若真实试运行证明“知识库独立重建”或“历史批次离线校验”确有独立业务需求，必须先补充任务类型、幂等规则、版本影响、失败恢复和验收方式，获得确认后才能增加新 Celery 任务。

## 7. 当前证据与未验证边界

接收层已实现`CeleryTaskDispatcher`并有合成回归：固定任务名、专用队列、单一规范 UUID 参数和空`kwargs`均已断言；数据库批次/任务提交在调用投递器之前完成。短暂故障只会在数据库创建新的受控`task_id`后，以 10 秒延迟投递该新 ID；没有 Celery `autoretry`。测试没有连接 Redis、启动 Worker 或读取真实文件。

当前公开合成回归已覆盖首次投递失败保留`pending`任务，以及 Worker 创建恢复尝试后 `send_task` 因模拟 Redis 故障失败时，第二次尝试仍保留为`pending`。另有新 Worker 实例处理停机期间遗留`pending`任务、重放已完成`task_id`不二次发布的回归。当前证据层级仍仅为“代码与合成自动测试通过”，不代表真实异步导入、broker/Worker 可用性、真实消息重投递、性能、Web 页面或受控试运行已经工作。

## 8. 后续衔接

缓存对象、Key、TTL 和发布后的失效方式已固定在 [CACHE_CONTRACT.md](CACHE_CONTRACT.md)，日志字段、指标、告警阈值起点和处理人已固定在 [OBSERVABILITY_CONTRACT.md](OBSERVABILITY_CONTRACT.md)，依赖失败矩阵已固定在 [FAILURE_MATRIX.md](FAILURE_MATRIX.md)，版本合同已固定在 [VERSION_CONTRACT.md](VERSION_CONTRACT.md)，最小安全边界已固定在 [SECURITY_BOUNDARY.md](SECURITY_BOUNDARY.md)，部署/备份/恢复/回滚合同已固定在 [DEPLOYMENT_PLAN.md](DEPLOYMENT_PLAN.md)，环境隔离与安全模板已固定在 [ENVIRONMENT_CONTRACT.md](ENVIRONMENT_CONTRACT.md)，均不改变数据库为业务事实来源的边界。下一项建立数据库迁移和初始化管理员方式。
