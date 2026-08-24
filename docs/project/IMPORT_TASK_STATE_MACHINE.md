# QA Core 导入任务状态机合同

> 状态：`0.1-partially-implemented-synthetic`（公开合成 SQLite 已验证接收、候选入库、原子数据版本发布与提交后缓存清理接口；未运行真实 Worker 或 Pilot 数据库）
>
> 确认日期：2026-08-23
>
> 适用范围：第一版本机导入与文档索引流程

## 1. 目标与核心结论

每一次导入批次都要有一条持久化的 `import_task` 记录。`task_id` 是 API、队列和 Worker 共同使用的内部任务标识；Redis 未来只负责投递该 ID，**不承担任务状态的唯一事实来源**。

首版状态集合固定为六种，且没有隐含的“跳过”“取消”“重试中”状态：

```text
pending → validating → processing → indexing → completed
                 ↘         ↘            ↘
                            failed
```

- `completed` 是唯一允许发布候选 `data_version`（以及适用时 `knowledge_base_version`）的终态。
- `failed` 是该次尝试的终态；恢复只能依照 [IMPORT_RECOVERY_CONTRACT.md](IMPORT_RECOVERY_CONTRACT.md) 创建同批次的新尝试，绝不让失败任务回跳。
- 当前已发布版本在任何非 `completed` 状态下都必须继续可查，候选版本不可被问答读取。当前实现由`resolve_current_published_data_version`只选择已发布、具备发布时间且未退役的版本；仅当 9 个当前 Checkpoint 都存在且索引结果为“无授权文档，不适用”时，Worker 才在同一事务内完成`indexing → completed`与数据版本切换。

## 2. 任务、批次、文件与版本的关系

| 对象 | 身份与职责 | 不能替代什么 |
| --- | --- | --- |
| `import_batch` | 一次负责人提交的来源、用途、文件集合和数据范围 | 不是 Worker 执行状态的唯一记录 |
| `import_file` | 批次中的每个文件指纹、实体类型、私有存储引用和行数对账 | 不保存文件正文或任务状态 |
| `import_task` | 对该批次执行校验、处理、索引和发布的持久状态机 | 不保存原始文件、业务行、密钥或队列消息正文 |
| `data_version` | 候选或已发布的结构化事实集合 | 不记录每一步执行进度 |
| `knowledge_base_version` | 候选或已发布的授权知识集合 | 不记录任务调度和重试 |

第一版每条 `import_task` 的任务类型固定为 `INGEST_AND_PUBLISH`。一个 `import_batch` 可以有多条按顺序发生的尝试（初始尝试及受控恢复尝试），但同一时刻只能有一条活跃尝试。未来若出现独立维护任务，必须先扩展任务类型合同，不能让不同任务共用同一 `task_id` 或覆盖既有尝试记录。

已成功发布文件的重复上传在创建任务之前返回既有批次/任务结果；它不是 `completed → pending` 的新一轮执行。相同来源导出编号但不同指纹的情况则按导入合同隔离，并在对应任务中进入 `failed`。

## 3. 状态定义与进入条件

| 状态 | 含义 | 进入前必须满足 | 此状态允许做什么 | 禁止做什么 |
| --- | --- | --- | --- | --- |
| `pending` | API 已原子登记批次、文件清单和任务，但 Worker 尚未开始 | `import_batch`、至少一个 `import_file`、`task_id` 和私有文件引用已存在 | 等待未来队列/Worker领取；页面可显示“已接收，未开始” | 读取候选数据、发布版本、把文件内容放进队列 |
| `validating` | Worker 正在检查来源/授权、文件、字段、类型、稳定键、时间/币种、行数和业务门禁 | 任务原状态为 `pending` | 形成聚合校验结果；必要时创建不可查询的候选版本记录 | 写入已发布事实、把接收时间冒充来源导出时间、静默修改异常行 |
| `processing` | 校验通过后，在候选版本中转换、关联、对账并写入受控结构化事实 | `validating` 通过所有硬门禁；候选版本存在 | 处理商品快照、订单明细和版本关联；为后续对账准备受控计数 | 查询候选版本、累计到旧版本、生成库存/退款等缺失事实 |
| `indexing` | 对本批已授权文档进行本地解析/索引校验，并确认知识版本可追溯 | `processing` 的结构化处理已通过 | 构建或校验本地知识索引；无授权文档时记录“无需索引”并继续 | 调用当前禁用的外部模型/Embedding/Rerank；把文档正文放进任务消息 |
| `completed` | 当前实现中的全部必需 Checkpoint 和索引要求通过，发布事务已经完成 | `indexing` 完成；候选版本满足当前发布门禁 | 原子发布新的 `data_version`；有授权文档时才允许另行发布 `knowledge_base_version` | 再次修改该版本的事实或把同任务当作新重试 |
| `failed` | 任一硬门禁、处理、索引或发布前检查失败；没有发布新版本 | 从 `validating`、`processing` 或 `indexing` 进入 | 保存受控失败码、失败发生状态和私有隔离引用；页面显示可理解的失败类别 | 继续发布、推进当前版本、自动重试或伪造完成 |

`indexing` 不意味着每个导入都有文档。只有订单/商品文件且没有授权文档时，Worker 仍经过该状态，确认“本批知识索引不适用”后才能进入 `completed`；这避免把“没有文档”误写为“索引已经成功”。

## 4. 合法转换与不变量

```mermaid
stateDiagram-v2
    [*] --> pending: API 原子创建批次、文件与任务
    pending --> validating: Worker 领取 task_id
    validating --> processing: 所有硬校验通过
    validating --> failed: 校验/授权/来源/字段门禁失败
    processing --> indexing: 候选事实、关联与对账通过
    processing --> failed: 转换、关联或对账失败
    indexing --> completed: 索引要求和发布门禁通过，原子发布
    indexing --> failed: 索引或发布前检查失败
    completed --> [*]
    failed --> [*]
```

| 不变量 | 要求 |
| --- | --- |
| 顺序 | 不允许 `pending` 直接到 `processing/indexing/completed`；不允许 `validating` 直接到 `indexing/completed`；不允许任何状态回跳 |
| 发布 | 只有 `indexing → completed` 的同一发布事务可将候选版本标记为已发布；若没有文档，则“无需索引”仍必须作为 indexing 阶段的受控结果 |
| 可查询性 | `pending`、`validating`、`processing`、`indexing`、`failed` 对应的候选事实/知识版本均不可查询；旧已发布版本保持可查询 |
| 失败 | `failed` 必须带 `failed_from_state` 和受控 `failure_code`；原始行、完整文件路径、密钥和堆栈全文不写入普通状态记录 |
| 并发 | 同一 `task_id` 同一时刻只能有一个有效状态推进者；具体领取锁、乐观锁或数据库语句留到实现阶段验证 |
| 重试 | 不允许 `failed → pending` 或在状态机内增加“重试中”；恢复合同通过新建`attempt_no + 1`任务、关联`recovered_from_task_id`实现，并受 Checkpoint 与输入清单指纹门禁约束 |
| 写操作 | 状态机只管理导入与知识版本，不执行退款、取消订单、库存调整、支付或其他业务写操作 |

## 5. 状态与版本可见性的对应

| 任务状态 | 候选 `data_version` | 已发布 `data_version` | 候选/已发布知识版本 | 用户可见结果 |
| --- | --- | --- | --- | --- |
| `pending` | 尚未创建或不可查询 | 保持旧版本 | 尚未创建或不可查询 | 已接收，等待处理 |
| `validating` | 可创建候选记录，但不可查询 | 保持旧版本 | 不可查询 | 校验中 |
| `processing` | 写入候选事实，不可查询 | 保持旧版本 | 不可查询 | 处理中 |
| `indexing` | 候选事实完整但不可查询 | 保持旧版本 | 本地索引构建/核验中，不可查询 | 索引与发布前检查中 |
| `completed` | 原子成为已发布版本 | 新版本成为当前可查版本 | 适用时一并发布 | 已完成，显示版本、日期范围和来源时间 |
| `failed` | 拒绝/隔离或保留为不可查询候选 | 保持旧版本 | 拒绝/隔离或保持旧版本 | 失败，显示受控失败类别和下一步提示 |

数据版本发布与知识版本发布必须各自具有可追溯记录。结构化批次没有授权文档时，`completed` 只发布 `data_version`；不能创建空的 `knowledge_base_version` 来伪装 RAG 已启用。

## 6. `import_task` 的最小持久字段

本节补充 `DATABASE_SCHEMA.md` 中的任务表。它只保存状态与受控元数据，不保存 Checkpoint 明细、重试队列数据或文件内容；Checkpoint 明细由`import_task_checkpoint`保存。

| 字段 | 类型/约束 | 用途与边界 |
| --- | --- | --- |
| `task_id` | `UUID`，主键 | API、队列与 Worker 的唯一任务引用 |
| `batch_id` | 外键 → `import_batch`，非空 | 所属批次；同一批次可以保留多次顺序尝试 |
| `attempt_no` | `INTEGER`，非空 | 批次内从 1 开始递增；与`batch_id`联合唯一 |
| `recovered_from_task_id` | 自引用外键 → `import_task`，可空 | 恢复尝试指向其失败来源任务 |
| `manifest_fingerprint` | `TEXT`，非空 | 已锁定输入清单的摘要；恢复时必须一致 |
| `task_type` | `TEXT`，非空 | 首版固定 `INGEST_AND_PUBLISH`；扩展类型需另行设计 |
| `state` | `TEXT`，非空 | 严格限制为六种已定义状态 |
| `created_at` / `state_changed_at` | `TIMESTAMPTZ`，非空 | 任务创建和最近一次状态变化 |
| `claimed_at` / `finished_at` | `TIMESTAMPTZ`，可空 | 被 Worker 领取、进入终态的时间；不是业务数据时间 |
| `failed_from_state` | `TEXT`，可空 | 仅在 `failed` 时记录校验/处理/索引来源状态 |
| `failure_code` | `TEXT`，可空 | 受控失败类别；失败矩阵与具体文案在后续任务定义 |
| `created_by_user_id` | 外键 → `app_user`，非空 | 任务归属和审计 |

关键约束：`(batch_id, attempt_no)`唯一；同一批次在`pending`、`validating`、`processing`、`indexing`中最多一条活跃尝试；`task_type=INGEST_AND_PUBLISH`；`state`只能是`pending`、`validating`、`processing`、`indexing`、`completed`、`failed`；`failed_from_state/failure_code`只在`failed`时非空；`finished_at`只在`completed/failed`时非空。更细的 Checkpoint 名称、尝试上限和恢复水位见恢复合同。

## 7. 当前 DataCo 与实现边界

- DataCo 当前只允许 `HISTORICAL_FULL`，没有每日变更集、实时源、库存、退款或授权售后文档；状态机不能改变这些事实边界。
- DataCo 导入成功后，只能发布商品快照与订单明细所在的历史数据版本；没有文档时索引阶段为“不适用”，RAG 仍返回缺少授权文档。
- 公开合成 SQLite 已验证任务接收、候选数据写入、Checkpoint、有限重试、失败隔离、原子数据版本发布与提交后缓存清理接口；未安装或连接真实 PostgreSQL、Redis 或 Worker，未读取真实文件。
- 因此本文件不证明真实异步导入、真实恢复、真实数据版本发布、Redis 物理清理或 Web 任务页面已经工作。

## 8. 下一任务衔接

Checkpoint、幂等键、失败恢复和重复上传规则已固定在 [IMPORT_RECOVERY_CONTRACT.md](IMPORT_RECOVERY_CONTRACT.md)，Redis/Celery 长任务边界已固定在 [REDIS_CELERY_BOUNDARY.md](REDIS_CELERY_BOUNDARY.md)，缓存合同已固定在 [CACHE_CONTRACT.md](CACHE_CONTRACT.md)，可观察性合同已固定在 [OBSERVABILITY_CONTRACT.md](OBSERVABILITY_CONTRACT.md)，依赖失败矩阵已固定在 [FAILURE_MATRIX.md](FAILURE_MATRIX.md)，版本合同已固定在 [VERSION_CONTRACT.md](VERSION_CONTRACT.md)，最小安全边界已固定在 [SECURITY_BOUNDARY.md](SECURITY_BOUNDARY.md)，部署/备份/恢复/回滚合同已固定在 [DEPLOYMENT_PLAN.md](DEPLOYMENT_PLAN.md)，环境隔离与安全模板已固定在 [ENVIRONMENT_CONTRACT.md](ENVIRONMENT_CONTRACT.md)，不得反向修改本文件规定的六个状态与发布门禁。下一项建立数据库迁移和初始化管理员方式。
