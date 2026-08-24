# QA Core 导入 Checkpoint、幂等与恢复合同

> 状态：`0.1-partially-implemented-synthetic`（Checkpoint 与重复提交门禁已在公开合成测试库验证；未运行真实数据导入、Redis 或实际 Worker）
>
> 确认日期：2026-08-23
>
> 适用范围：本机 `HISTORICAL_FULL` 及未来经批准的每日导入模式

## 1. 目标与结论

本合同解决四件事：任务中断后从哪里继续、重复消息怎样不重复写入、同一文件再上传怎样处理、失败后何时允许恢复。

核心原则：

1. 原始文件、批次清单和已发布版本不可被恢复流程覆盖；
2. 一个失败的 `import_task` 永远保持 `failed`，恢复时创建新的任务尝试，而不是让失败任务回跳；
3. 每次恢复前重新核对不可变输入指纹；内容变化必须新建批次，不能复用旧任务或旧 Checkpoint；
4. Checkpoint 只记录可安全重放的步骤级完成证据，不记录原始行、文件正文、密钥、完整路径或完整错误堆栈；
5. 无论重复上传、重复消息还是 Worker 中断，都不能让候选/已发布版本累计两次订单、商品或文档。

当前 DataCo 只允许 `HISTORICAL_FULL`。本合同为未来每日模式准备规则，但不把它们表述为已可用。

## 2. 持久对象与关联

| 对象 | 新增/调整后的职责 |
| --- | --- |
| `import_batch` | 不可变地记录一次来源提交、文件清单、用途和范围；内容修正必须新建批次 |
| `import_task` | 一次执行尝试；同一批次可顺序拥有多个尝试，但任意时刻最多一个活跃尝试 |
| `import_task_checkpoint` | 某次任务尝试已完成的步骤证据；只要输入或处理器版本变化，就不能盲目复用 |
| `import_file` | 文件 SHA-256、实体类型、私有引用及`incoming/quarantined`状态；是恢复前重新校验的输入证据 |
| `import_failure_report` | 永久失败的受控错误分类、用户说明和处理建议；不含原始输入内容 |
| `data_version` | 候选/发布版本；只有发布事务成功后才可查询 |

```mermaid
flowchart LR
    B[import_batch<br/>不可变输入] --> F[import_file<br/>文件指纹]
    B --> T1[import_task 尝试 1]
    T1 --> C1[checkpoint 记录]
    T1 -->|失败且符合恢复条件| T2[import_task 尝试 2]
    T2 --> C2[checkpoint 记录]
    T2 -->|发布事务成功| V[data_version 已发布]
    T1 -.失败审计保留.-> A[不回跳，不覆盖]
```

状态机仍只有六种状态。恢复不是 `failed → pending`，而是新建 `attempt_no + 1` 的任务，从 `pending` 开始，且通过 `recovered_from_task_id` 指向失败尝试。

## 3. 幂等键

所有键都基于受控元数据或来源稳定键，使用字符串原值/哈希，不读取或输出原始明细内容。

| 层级 | 幂等键 | 规则 |
| --- | --- | --- |
| 文件 | `file_sha256` | 同一文件字节内容的唯一指纹；同一批次内 `(entity_kind, file_sha256)` 唯一 |
| 批次清单 | `manifest_fingerprint` | `SHA-256(source_system, source_export_id, batch_type, schema_version, 按entity_kind排序的file_sha256列表)`；仅相同清单才视为同一输入 |
| 来源导出 | `(source_system, source_export_id)` | 已成功发布后若相同来源导出编号出现不同清单指纹，必须隔离；不能猜测哪份更正确 |
| 商品快照 | `(data_version_id, product_key)` | 同一候选版本内每个稳定商品只有一个快照 |
| 订单明细 | `(data_version_id, source_order_detail_id)` | 同一候选版本内每条来源订单明细只写一次；不能用订单号或订单加商品替代 |
| 文档成员 | `(knowledge_base_version_id, document_version_id)` | 同一知识版本中不重复纳入同一文档版本 |
| Checkpoint | `(task_id, checkpoint_key)` | 同一任务尝试中每个步骤只完成一次；重复消息读取既有结果 |
| 任务尝试 | `(batch_id, attempt_no)` | 同一批次的尝试号严格递增，`recovered_from_task_id` 只指向同一批次的失败任务 |

当前实现另将`idempotency_key = SHA-256(manifest_fingerprint, business_date_start, business_date_end)`保存在`import_batch`并设为唯一。只有文件清单和业务日期范围都相同时才复用既有批次；接收时间、文件名、生成的私有存储键和队列消息 ID 均不参与计算。

`manifest_fingerprint` 必须由实现用规范化字段顺序和明确分隔符计算；文件名、接收时间、绝对路径和队列消息 ID 不进入该指纹，避免同一输入因环境差异被误认为新批次。

## 4. Checkpoint 设计

### 4.1 `import_task_checkpoint` 最小字段

| 字段 | 类型/约束 | 用途与边界 |
| --- | --- | --- |
| `checkpoint_id` | `UUID`，主键 | 内部记录身份 |
| `task_id` | 外键 → `import_task`，非空 | 属于一次具体尝试 |
| `checkpoint_key` | `TEXT`，非空 | 已定义的步骤名 |
| `sequence_no` | `SMALLINT`，非空 | 该任务内的固定顺序 |
| `input_fingerprint` | `TEXT`，非空 | 当前步骤所依据的清单/候选版本/索引清单哈希 |
| `handler_version` | `TEXT`，非空 | 处理逻辑/映射合同版本；变更后不可盲目跳过步骤 |
| `summary_json` | 受限 `JSONB`，非空 | 只保存行数、哈希、版本 ID、错误类别等聚合元数据 |
| `completed_at` | `TIMESTAMPTZ`，非空 | 完成时间 |

约束：`UNIQUE(task_id, checkpoint_key)` 和 `UNIQUE(task_id, sequence_no)`；不存在“部分完成”的 Checkpoint 行。步骤未完成、事务回滚或输出摘要与输入指纹不一致时，不创建完成记录。

### 4.2 固定 Checkpoint 列表

| 顺序 | Checkpoint | 所属状态 | 完成条件 | 恢复时的处理 |
| ---: | --- | --- | --- | --- |
| 10 | `MANIFEST_LOCKED` | `pending` | 批次、文件清单、`manifest_fingerprint`、私有文件引用已原子登记 | 每次恢复都重新核对；不因旧记录跳过 |
| 20 | `INPUTS_VERIFIED` | `validating` | 每个私有文件可访问、SHA-256 与清单一致、来源授权与模式匹配 | 每次恢复都重新执行，避免文件丢失/替换 |
| 30 | `SCHEMA_AND_KEYS_VALIDATED` | `validating` | 表头、类型、时间/币种、必填、稳定键、外键和禁止字段门禁通过 | 仅当输入指纹和 `handler_version` 一致时可复用；否则重验 |
| 40 | `CANDIDATE_VERSION_ALLOCATED` | `processing` | 已创建不可查询候选 `data_version`，且绑定批次和模式 | 若版本仍是同批次候选则复用；否则失败并人工处理 |
| 50 | `PRODUCT_SNAPSHOT_STAGED` | `processing` | 商品快照已按候选版本写入并完成行数/唯一性核对 | 复验输出摘要和唯一键；不重复插入 |
| 60 | `ORDER_FACTS_STAGED` | `processing` | 订单明细已按候选版本写入并完成行数/唯一性/商品关联核对 | 复验输出摘要和幂等键；不重复累计 |
| 70 | `RECONCILIATION_PASSED` | `processing` | 公式、行数、关联、受影响范围与黄金问题门禁通过 | 输入、版本或口径合同变化时必须重算 |
| 80 | `INDEX_REQUIREMENT_DECIDED` | `indexing` | 明确本批是否有已授权文档需要索引 | 可复用，但授权范围改变时必须重新判断 |
| 90 | `INDEX_VERIFIED_OR_NA` | `indexing` | 本地索引已验证，或记录无授权文档因而不适用 | 索引清单/文档版本变化时重新执行；不调用当前禁用云端服务 |
| 100 | `PUBLICATION_COMMITTED` | `completed` | 发布事务提交：新版本可查、旧版本留存、任务终态已写入 | 重复消息只读取此记录并返回完成，不再次发布 |

`PUBLICATION_COMMITTED` 必须与 `data_version` 可查询性切换在同一数据库事务中写入。它不是一个可以先写后补发布的普通日志点。

## 5. 恢复规则

### 5.1 可以创建新尝试的前提

失败任务仅在以下全部条件满足时才允许建立下一次尝试：

1. 失败类别是短暂基础设施问题，例如 Worker 中断、暂时性数据库连接中断、私有文件区暂时不可访问或本地索引进程中断；
2. 原批次未产生 `PUBLICATION_COMMITTED`，也没有其他活跃任务尝试；
3. 所有 `import_file` 的当前 SHA-256 与不可变清单一致；
4. `manifest_fingerprint`、来源导出编号、`schema_version`、授权范围和批次模式均未变化；
5. 新尝试号未超过上限：初始尝试加最多 **2 次**受控恢复尝试（单批次最多 3 次）；
6. 恢复尝试从最近一个可验证 Checkpoint 的下一步开始，并保留失败尝试记录。

恢复只能产生新的 `import_task(attempt_no + 1, state=pending, recovered_from_task_id=...)`。失败任务不改回 `pending`，不删除旧 Checkpoint，也不篡改失败码。

### 5.2 必须新建批次、不能恢复的情形

| 情形 | 正确处理 |
| --- | --- |
| 来源导出编号相同但文件指纹/清单不同 | 隔离；要求来源确认并生成新的 `source_export_id` 与新批次 |
| 表头、字段、金额单位、时间解释、稳定键或授权范围发生变化 | 新批次；旧 Checkpoint 不能复用 |
| 文件缺失、损坏或 SHA-256 不一致 | 不恢复；重新取得文件后新建批次 |
| 禁止字段、个人信息、未知商品、冲突明细、公式/对账/黄金问题校验失败 | 当前实现将仍在`incoming`的私有文件转入`quarantine`并写入受控报告；修正来源后新建批次，不能对旧版本原地修补 |
| 已发布版本发现后续业务修正 | 按导入模式创建新的修订批次和新候选版本；旧报告仍按旧版本可追溯 |
| 已达到 3 次尝试上限 | 停止自动/受控恢复，要求人工排查后以新批次重新提交 |

### 5.3 恢复时从哪里开始

| 最新有效 Checkpoint | 新尝试必须执行的第一步 | 不允许跳过的核对 |
| --- | --- | --- |
| 无，或只有 `MANIFEST_LOCKED` | `INPUTS_VERIFIED` | 文件 SHA-256、授权、批次模式 |
| `INPUTS_VERIFIED` | `SCHEMA_AND_KEYS_VALIDATED` | 输入清单仍一致 |
| `SCHEMA_AND_KEYS_VALIDATED` | `CANDIDATE_VERSION_ALLOCATED` | 映射/处理器版本仍一致 |
| `CANDIDATE_VERSION_ALLOCATED` | `PRODUCT_SNAPSHOT_STAGED` | 候选版本仍属于该批次且不可查询 |
| `PRODUCT_SNAPSHOT_STAGED` | `ORDER_FACTS_STAGED` | 商品输出摘要、唯一键和候选版本一致 |
| `ORDER_FACTS_STAGED` | `RECONCILIATION_PASSED` | 订单输出摘要、唯一键和商品关联一致 |
| `RECONCILIATION_PASSED` | `INDEX_REQUIREMENT_DECIDED` | 口径、基准和候选版本仍一致 |
| `INDEX_REQUIREMENT_DECIDED` | `INDEX_VERIFIED_OR_NA` | 文档授权、文档版本和索引清单仍一致 |
| `INDEX_VERIFIED_OR_NA` | `PUBLICATION_COMMITTED` | 发布前再次确认候选版本未被查询、旧版本仍可用 |
| `PUBLICATION_COMMITTED` | 不创建恢复任务 | 返回既有完成结果 |

每次恢复都必须重做 `INPUTS_VERIFIED`。之后能否跳过步骤，取决于该 Checkpoint 的输入指纹和 `handler_version` 都与新尝试一致；任一不一致即从对应验证步骤重新开始，而不是相信旧成功记录。

## 6. 重复上传与重复投递矩阵

| 事件 | 判定依据 | 系统动作 | 是否创建新批次/任务 | 当前版本 |
| --- | --- | --- | --- | --- |
| 同一成功文件再次上传 | 相同清单与业务日期范围对应的`idempotency_key`，原批次已完成发布 | 返回原批次、原任务和已发布版本 | 否/否 | 不变 |
| 同一失败批次再次点击上传 | 相同清单，失败类别可恢复且尝试未超限 | 不重复上传文件；按恢复规则创建新任务尝试 | 否/是 | 不变 |
| 同一失败批次但属于数据/授权错误 | 相同清单，但失败不可恢复 | 返回失败原因和新批次要求 | 否/否 | 不变 |
| 同一 `source_export_id` 不同文件内容 | 清单/文件 SHA 不同 | 隔离并要求新的来源导出编号 | 否/否 | 不变 |
| 新修订快照覆盖相同业务日期 | 新来源导出编号、新清单，模式允许 | 建立新批次、新候选版本；发布时按合同替换范围 | 是/是 | 成功后才变 |
| 队列重复投递同一活跃 `task_id` | 同一任务状态和 Checkpoint | 领取者读取状态/Checkpoint；不重复写入 | 否/否 | 不变 |
| 队列重复投递已完成 `task_id` | `PUBLICATION_COMMITTED` 存在 | 返回完成结果，不再次发布 | 否/否 | 不变 |
| Worker 在发布事务后、响应前中断 | 已有 `PUBLICATION_COMMITTED` | 下次投递读取已发布结果 | 否/否 | 已发布版本保持 |

## 7. 数据库约束与实现责任

本合同新增逻辑对象：

- `import_task.attempt_no`：同批次从 1 起严格递增；`UNIQUE(batch_id, attempt_no)`；
- `import_task.recovered_from_task_id`：可空自引用外键，只能指向同一批次的失败任务；
- `import_task.manifest_fingerprint`：非空，绑定本次尝试输入；
- `import_task_checkpoint`：按第 4 节字段与唯一约束保存；
- 活跃尝试约束：同一 `batch_id` 在 `pending/validating/processing/indexing` 中至多一条任务；实现时用 PostgreSQL 部分唯一索引或等价事务保护。

实现阶段必须使用数据库事务和唯一约束保证上述规则；不能只靠 Worker 内存、Redis 可见性超时、文件名或前端按钮禁用。Redis/Celery 的领取、确认、延迟和重投递边界见 [REDIS_CELERY_BOUNDARY.md](REDIS_CELERY_BOUNDARY.md)，且不能覆盖数据库合同。

## 8. 与状态机及数据版本的关系

- [IMPORT_TASK_STATE_MACHINE.md](IMPORT_TASK_STATE_MACHINE.md) 仍定义六种状态及单次尝试内的合法转换；本合同只补充“失败后为什么、如何创建新尝试”。
- [DATA_IMPORT_CONTRACT.md](DATA_IMPORT_CONTRACT.md) 仍定义来源模式、文件指纹、修订与原子发布语义；本合同将其落实为可持久化的 Checkpoint/幂等规则。
- 当前 DataCo 的历史全量批次可使用这些设计，但在数据库、Worker 和私有文件接入实际完成前，不得表述为已具备断点续跑、自动重试或重复上传处理能力。

## 9. 未验证边界与下一任务

公开合成 SQLite 测试已验证：相同清单与相同业务日期范围只保留一个批次、一个任务和一组文件记录，且不再次投递；同一清单但业务日期范围不同会建立新批次。还验证了永久数据错误不创建恢复尝试、两份敏感字段合成输入被隔离且有不泄漏原始字段/路径的报告；临时私有存储读取失败最多创建两次新尝试、仍保留输入且不生成永久报告，第三次失败后停止。

公开合成恢复回归还覆盖：Worker 未领取任务即停止时，任务保持`pending`，新的 Worker 实例可以在重启后完成该任务；已完成任务在重启后被重复投递时只返回既有完成状态，不会新增数据版本、商品快照或订单明细。首次上传时 Redis 不可用会保留`pending`任务；Worker 创建恢复尝试后 Redis 再次不可用时，第二次尝试同样保持`pending`，不会丢失或伪称已投递。

这些都是 Gate 2 的进程内公开合成测试，不代表真实 Worker 在领取后被强制中断的自动恢复，也不代表 Pilot PostgreSQL、Redis、Celery 进程、真实队列重投递、真实文件或真实重复上传已经验证。

Redis/Celery 已确定只处理导入长任务并遵守本合同，Redis 缓存边界已固定在 [CACHE_CONTRACT.md](CACHE_CONTRACT.md)，可观察性合同已固定在 [OBSERVABILITY_CONTRACT.md](OBSERVABILITY_CONTRACT.md)，依赖失败矩阵已固定在 [FAILURE_MATRIX.md](FAILURE_MATRIX.md)，版本合同已固定在 [VERSION_CONTRACT.md](VERSION_CONTRACT.md)，最小安全边界已固定在 [SECURITY_BOUNDARY.md](SECURITY_BOUNDARY.md)，部署/备份/恢复/回滚合同已固定在 [DEPLOYMENT_PLAN.md](DEPLOYMENT_PLAN.md)，环境隔离与安全模板已固定在 [ENVIRONMENT_CONTRACT.md](ENVIRONMENT_CONTRACT.md)。下一项建立数据库迁移和初始化管理员方式；不改变数据版本、任务状态、幂等键和恢复门禁。
