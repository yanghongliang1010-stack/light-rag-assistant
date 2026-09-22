# QA Core 最小正式表结构合同

> **当前实现核对（2026-09-21）：** 本文前半部分保留阶段 3 的表结构设计。当前迁移头已到`0035_import_connector_drafts`；早期“尚未实现”列表仅是历史缺口，不是当前运行结论。运行级事实以迁移文件、[最终运行档案](FINAL_OPERATION_PROFILE.md) 与 `STATUS.md` 为准。

> 状态：`0.1-confirmed`（设计合同；未创建 PostgreSQL、未写迁移、未导入任何真实数据）
>
> 确认日期：2026-08-23
>
> 正式目标：PostgreSQL 16，本机单用户、单业务单元

## 1. 设计结论

第一版的数据库由三层组成：

1. **身份与导入层**：谁登录、谁提交了哪一个批次、文件和候选版本从哪里来；
2. **版本化业务事实层**：同一份已发布 `data_version` 内的商品快照和订单明细事实；
3. **知识与问答追溯层**：授权文档版本、知识库版本、问答的路由结果、所用版本与用户反馈。

设计的核心规则是：**问答只能读取一个已发布的数据版本和（适用时）一个已发布的知识库版本。** 候选、失败、隔离版本，以及未经授权的文档都不能成为答案来源。

当前 DataCo 只允许落入“商品主数据快照”和“订单明细事实”两类表。库存、退款、成本、分润、售后、直播场次和订单状态历史仍缺少来源事实；它们不会因为数据库里预留了名字就变成可回答能力。

## 2. 关系总览

```mermaid
erDiagram
    APP_USER ||--o{ AUTH_SESSION : has
    APP_USER ||--o{ IMPORT_BATCH : submits
    IMPORT_BATCH ||--o{ IMPORT_FILE : contains
    IMPORT_BATCH ||--o{ IMPORT_TASK : schedules
    IMPORT_TASK ||--o{ IMPORT_TASK_CHECKPOINT : records
    IMPORT_BATCH ||--o| DATA_VERSION : creates
    DATA_VERSION ||--o{ PRODUCT_SNAPSHOT : contains
    PRODUCT ||--o{ PRODUCT_SNAPSHOT : appears_in
    DATA_VERSION ||--o{ ORDER_DETAIL_FACT : contains
    PRODUCT_SNAPSHOT ||--o{ ORDER_DETAIL_FACT : validates_product_in_same_version
    KNOWLEDGE_DOCUMENT ||--o{ KNOWLEDGE_DOCUMENT_VERSION : has
    KNOWLEDGE_BASE_VERSION ||--o{ KNOWLEDGE_BASE_MEMBER : contains
    KNOWLEDGE_DOCUMENT_VERSION ||--o{ KNOWLEDGE_BASE_MEMBER : included_in
    APP_USER ||--o{ QUESTION_EXECUTION : asks
    AUTH_SESSION ||--o{ QUESTION_EXECUTION : authorizes
    DATA_VERSION ||--o{ QUESTION_EXECUTION : supplies_facts
    KNOWLEDGE_BASE_VERSION ||--o{ QUESTION_EXECUTION : supplies_knowledge
    QUESTION_EXECUTION ||--o{ EXECUTION_DOCUMENT_EVIDENCE : cites
    KNOWLEDGE_DOCUMENT_VERSION ||--o{ EXECUTION_DOCUMENT_EVIDENCE : cited_by
    QUESTION_EXECUTION ||--o| FEEDBACK : receives
    APP_USER ||--o{ FEEDBACK : submits
```

`PRODUCT` 是稳定商品身份，`PRODUCT_SNAPSHOT` 是某个数据版本中的展示属性。`ORDER_DETAIL_FACT` 不直接引用“当前商品”，而是通过 `(data_version_id, product_id)` 对应同一版本的商品快照，防止新导入的商品名称或状态静默改写旧回答。

## 3. 通用命名、类型与安全规则

| 规则 | 约定 |
| --- | --- |
| 内部主键 | 使用 `UUID`；不把来源订单号、商品编号、文件名或 Cookie 当内部主键 |
| 来源标识 | 一律使用 `TEXT`，保留来源字符串语义，不把商品/订单编号转换为数字 |
| 金额与比例 | 使用 PostgreSQL `NUMERIC`，不使用二进制浮点；展示时才按指标合同保留位数 |
| 业务时间 | DataCo 的来源本地时间用 `TIMESTAMP` 保存，并同时保存 `business_date`；不伪装为已知时区的时间戳 |
| 系统审计时间 | 接收、创建、发布、失效等系统动作使用 `TIMESTAMPTZ` |
| 枚举值 | 首版使用受约束的 `TEXT`/检查约束；不在本任务中创建 PostgreSQL `ENUM`，避免后续状态调整需要破坏性变更 |
| 可扩展元数据 | 仅允许经过字段白名单的 `JSONB`，不得保存原始文件、完整问题、完整回答、密钥或任意来源 payload |
| 删除行为 | 已发布版本、批次、问答执行和反馈默认不可物理删除；需要更正时创建新版本或逻辑失效记录 |
| 私有边界 | 运行库、文件、备份与数据库日志均在仓库外私有区；仓库只保存本合同与合成测试夹具 |

所有实现的外键、唯一约束和检查约束都必须由迁移创建。本文只规定目标结构，不是可直接执行的 DDL。

## 4. 身份、会话、导入与版本表

### 4.1 `app_user`

唯一负责人账号的身份记录。第一版不做公开注册、多租户或复杂 RBAC。

| 字段 | 类型/约束 | 用途与边界 |
| --- | --- | --- |
| `user_id` | `UUID`，主键 | QA Core 内部用户标识 |
| `login_name` | `TEXT`，唯一、规范化后非空 | 登录名；不以邮箱或手机号作为必填身份 |
| `password_hash` | `TEXT`，非空 | 只保存强哈希结果，绝不保存密码、恢复码或 Cookie |
| `account_state` | `TEXT`，非空 | 预置账号的启用/禁用状态；具体登录失败/锁定策略留到认证实现 |
| `created_at` / `disabled_at` | `TIMESTAMPTZ` | 创建与逻辑禁用审计 |

第一版只有一个负责人账号，但仍保留此表，避免把“单用户”误做成无认证的公开页面。

### 4.2 `auth_session`

登录后的受控会话；它不是聊天记忆，也不保存业务事实。

| 字段 | 类型/约束 | 用途与边界 |
| --- | --- | --- |
| `session_id` | `UUID`，主键 | 内部会话身份 |
| `user_id` | 外键 → `app_user`，非空 | 会话属于哪个负责人 |
| `token_digest` | `TEXT`，唯一、非空 | Cookie/令牌的不可逆摘要；原始 token 不入库 |
| `issued_at` / `expires_at` / `revoked_at` | `TIMESTAMPTZ` | 会话生命周期；`expires_at` 必须晚于 `issued_at` |
| `last_seen_at` | `TIMESTAMPTZ`，可空 | 最后活动时间；不记录完整浏览器指纹 |
| `revocation_reason_code` | `TEXT`，可空 | 退出、过期、管理员禁用等受控原因码 |

删除用户不能级联删除已发生的问答与批次审计。会话失效后只停止授权，不删除对应的执行记录。

### 4.3 `import_batch`

一次用户提交的同一业务来源导入，是文件、校验、候选版本和最终发布的审计根节点。

| 字段 | 类型/约束 | 用途与边界 |
| --- | --- | --- |
| `batch_id` | `UUID`，主键 | 一次重试沿用同一批次，不用新编号绕开失败记录 |
| `submitted_by_user_id` | 外键 → `app_user`，非空 | 提交负责人 |
| `batch_type` | `TEXT`，非空 | `HISTORICAL_FULL`、`DAILY_CHANGESET` 或 `DAILY_PARTITION_SNAPSHOT`；当前 DataCo 只允许第一种 |
| `source_system` / `source_export_id` | `TEXT`，非空 | 来源命名空间与来源导出标识；相同来源导出编号不能对应不同内容 |
| `schema_version` | `TEXT`，非空 | 字段映射合同版本 |
| `idempotency_key` | `TEXT`，唯一、非空 | 由规范化文件清单指纹和声明的业务日期范围计算；同键提交返回既有批次/任务，不重复创建事实 |
| `source_exported_at` / `received_at` | 前者可空，后者 `TIMESTAMPTZ` 非空 | 来源导出时间不能由接收时间冒充 |
| `time_basis` / `timezone` / `currency` | `TEXT` | 时间解释、时区和金额币种；DataCo 必须记录源时区未知，不得假装 `Asia/Shanghai` |
| `session_mode` | `TEXT`，非空 | `NO_SESSION` 或经门禁验证的 `SESSION_LINKED`；当前 DataCo 固定前者 |
| `business_date_start/end` | `DATE`，可空 | 声明的业务覆盖范围；非连续日期另由文件清单说明 |
| `complete_snapshot` | `BOOLEAN`，非空 | 只有来源证明完整时才可以为真 |
| `previous_cursor/current_cursor` | `TEXT`，可空 | 只用于未来可靠变更集；DataCo 保持空值 |
| `authorization_scope_ref` | `TEXT`，非空 | 数据用途、展示和云端限制的登记引用，不保存原始授权材料 |
| `accepted_row_count` / `rejected_row_count` | `BIGINT`，可空 | 处理后聚合计数，不保存被拒绝原始行 |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | 系统审计 |

导入任务过程状态不保存在批次表中，而是由`import_task`持久化。批次描述“提交了什么”，任务描述“某一次受控尝试处理到哪一步”；同一批次可保留多次按顺序发生的尝试，但同一时刻只能有一条活跃尝试。数据版本是否可查询仍由自身发布状态控制。

### 4.4 `import_connector_draft`

`0035_import_connector_drafts`新增的本地连接计划。它只协助负责人从常见业务系统切换至受控 CSV
上传，不是第三方账户、同步任务或凭据库。

| 字段 | 类型/约束 | 用途与边界 |
| --- | --- | --- |
| `connector_draft_id` | `UUID`，主键 | 连接草稿身份，不用作外部系统标识 |
| `created_by_user_id` | 外键 → `app_user`，非空 | 仅创建人可读取自己的草稿摘要 |
| `connector_key` / `upload_profile_key` | `TEXT`，非空 | 受控目录中的来源和手动上传模板 |
| `connection_name` | `TEXT`，非空 | 非敏感的人类可读名称 |
| `sync_mode` / `authorization_method` / `schedule_key` | `TEXT`，受限枚举 | 已选接入计划；不代表连接已建立 |
| `resource_reference` / `authorization_scope_ref` | `TEXT`，非空 | 资源名称/ID和授权登记引用；页面/API均不回显 |
| `connection_state` | `TEXT`，受限枚举 | 仅`manual_export_ready`或`authorization_required`，不表示已连通 |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | 创建与修改审计 |

该表绝不保存密码、Cookie、OAuth 回调、访问凭据、原始业务行、外部 URL 或同步结果；它与`import_batch`
没有自动关联，真实上传仍须显式创建批次并经过预检、Worker 与发布门禁。

### 4.5 `import_task`

每条`import_task`都是一次首版`INGEST_AND_PUBLISH`尝试；`task_id`是未来 API、Redis 和 Worker 之间唯一传递的引用。失败恢复创建同批次的下一次受控尝试，不回写或重开已失败任务。

| 字段 | 类型/约束 | 用途与边界 |
| --- | --- | --- |
| `task_id` | `UUID`，主键 | 队列与 Worker 只携带此内部标识 |
| `batch_id` | 外键 → `import_batch`，非空 | 所属导入批次；可有多次顺序尝试 |
| `attempt_no` | `INTEGER`，非空，范围 1–3 | 批次内从 1 开始递增；与`batch_id`联合唯一，初始尝试加最多两次受控恢复 |
| `recovered_from_task_id` | 自引用外键 → `import_task`，可空 | 仅恢复尝试填写其失败来源任务 |
| `manifest_fingerprint` | `TEXT`，非空 | 已锁定输入清单的摘要；恢复时必须一致 |
| `task_type` | `TEXT`，非空 | 首版固定`INGEST_AND_PUBLISH`；其他类型须另行设计 |
| `state` | `TEXT`，非空 | 仅允许`pending`、`validating`、`processing`、`indexing`、`completed`、`failed` |
| `created_at` / `state_changed_at` | `TIMESTAMPTZ`，非空 | 创建与最近状态变化时间 |
| `claimed_at` / `finished_at` | `TIMESTAMPTZ`，可空 | Worker 领取与终态时间 |
| `failed_from_state` / `failure_code` | `TEXT`，可空 | 失败来源状态和受控错误代码；不存原始行或堆栈全文 |
| `created_by_user_id` | 外键 → `app_user`，非空 | 任务归属与审计 |

约束还包括同一`batch_id`在`pending`、`validating`、`processing`、`indexing`状态下至多一条任务的部分唯一索引。状态转换、进入条件和发布门禁见 [IMPORT_TASK_STATE_MACHINE.md](IMPORT_TASK_STATE_MACHINE.md)。Checkpoint、幂等和恢复规则见 [IMPORT_RECOVERY_CONTRACT.md](IMPORT_RECOVERY_CONTRACT.md)。本表不保存队列消息正文、完整文件路径、原始行或密钥。

### 4.6 `import_task_checkpoint`

每个有效 Checkpoint 都以追加式受控元数据记录；它只记录可恢复性判断所需的摘要，不保存原始文件、业务行、完整私有路径、密钥或队列消息正文。

| 字段 | 类型/约束 | 用途与边界 |
| --- | --- | --- |
| `checkpoint_id` | `UUID`，主键 | Checkpoint 记录身份 |
| `task_id` | 外键 → `import_task`，非空 | 所属尝试 |
| `checkpoint_name` | `TEXT`，非空 | 仅允许恢复合同定义的 10 个名称 |
| `checkpoint_status` | `TEXT`，非空 | `valid`、`invalid`或`superseded`；只有`valid`可作为恢复依据 |
| `input_manifest_fingerprint` | `TEXT`，非空 | 与任务锁定的清单摘要一致 |
| `candidate_data_version_id` | 外键 → `data_version`，可空 | 候选版本已分配后才允许填写 |
| `summary_fingerprint` | `TEXT`，非空 | 行数/对账/索引等摘要的指纹，不存业务内容 |
| `recorded_at` | `TIMESTAMPTZ`，非空 | 记录时间 |

约束：同一`task_id`和`checkpoint_name`最多一条`valid`记录；恢复仅信任同一清单指纹、且早于失败时间的最后一个`valid` Checkpoint。字段字典、恢复入口和不可恢复情形见 [IMPORT_RECOVERY_CONTRACT.md](IMPORT_RECOVERY_CONTRACT.md)。

### 4.7 `import_file`

一个批次可包含订单、商品等多个受控文件。原文件正文不进入该表。

| 字段 | 类型/约束 | 用途与边界 |
| --- | --- | --- |
| `import_file_id` | `UUID`，主键 | 文件记录身份 |
| `batch_id` | 外键 → `import_batch`，非空 | 所属批次 |
| `entity_kind` | `TEXT`，非空 | 例如 `ORDER_DETAIL`、`PRODUCT_MASTER`；必须与 `schema_version` 的白名单匹配 |
| `file_sha256` | `TEXT`，非空 | 幂等、重复上传和来源一致性核对 |
| `storage_key` | `TEXT`，非空 | 私有文件区的非公开引用，不保存绝对路径或文件正文 |
| `storage_state` | `TEXT`，非空 | 仅允许`incoming`或`quarantined`；永久失败后不再把该文件作为可处理输入 |
| `quarantined_at` | `TIMESTAMPTZ`，可空 | 实际进入隔离区的时间；仍在`incoming`时为空 |
| `declared_row_count` / `read_row_count` / `accepted_row_count` / `rejected_row_count` | `BIGINT`，可空 | 每类行数对账 |
| `byte_size` | `BIGINT`，可空 | 文件完整性元数据 |
| `created_at` | `TIMESTAMPTZ` | 接收审计 |

约束：同一批次内 `(entity_kind, file_sha256)` 唯一；已成功批次再次上传相同 `file_sha256` 时应返回既有结果，而不是再次写入业务事实。

### 4.8 `import_failure_report`

每个永久失败的任务至多保留一条面向用户的受控报告；它只记录错误代码、受控分类、可理解说明和下一步建议，不保存原始文件名、私有路径、原始行或堆栈。

| 字段 | 类型/约束 | 用途与边界 |
| --- | --- | --- |
| `failure_report_id` | `UUID`，主键 | 报告内部身份 |
| `task_id` | 外键 → `import_task`，唯一、非空 | 一次失败尝试最多一条报告 |
| `failure_code` | `TEXT`，非空 | 受控机器错误代码 |
| `error_category` | `TEXT`，非空 | 仅允许数据隐私、输入完整性、数据格式、数据质量或导入合同类别 |
| `user_message` / `recommended_action` | `TEXT`，非空 | 不含原始输入内容的中文说明与处理建议 |
| `created_at` | `TIMESTAMPTZ`，非空 | 报告创建审计 |

### 4.9 `data_version`

一个批次完成全部校验后形成一个候选数据版本；只有发布的版本可供结构化问答读取。

| 字段 | 类型/约束 | 用途与边界 |
| --- | --- | --- |
| `data_version_id` | `UUID`，主键 | 内部版本身份 |
| `version_key` | `TEXT`，唯一、非空 | 对外可显示的版本名，例如 `dataco_v1` |
| `origin_batch_id` | 外键 → `import_batch`，唯一、非空 | 该版本只能来自一个批次；一个批次至多形成一个版本 |
| `schema_version` / `source_system` / `session_mode` | `TEXT`，非空 | 查询和审计所需的来源与解释边界 |
| `data_date_start/end` | `DATE`，可空 | 已验证的业务日期范围 |
| `source_exported_at` / `received_at` | 前者可空，后者非空 | 数据新鲜度的真实来源；不能拿系统当前时间替代 |
| `visibility_state` | `TEXT`，非空 | 只允许候选、已发布、拒绝/隔离等可见性语义；任务步骤不是本字段职责；只有`published`才可能成为正式查询输入 |
| `published_at` / `retired_at` | `TIMESTAMPTZ`，可空 | 版本的可查询时间范围 |
| `rejection_reason_code` | `TEXT`，可空 | 版本未发布的受控原因 |
| `created_at` | `TIMESTAMPTZ`，非空 | 版本创建审计 |

约束：`published`必须带`published_at`，其余可见状态不得伪造发布时间；同一来源同一时刻最多一个未退役的`published`版本。`app.query_versions.resolve_current_published_data_version`是结构化查询解析当前版本的唯一入口：它只返回`published + published_at非空 + retired_at为空`的版本。`ImportPublicationService`在同一事务内先写旧版本`retired_at`，再将候选版本标为`published`并完成任务；候选、拒绝和隔离版本不得混入任何查询。

## 5. 当前可落地的业务事实表

### 5.1 `product`

商品的稳定身份表，不把名称、分类、价格或状态当主键。

| 字段 | 类型/约束 | 用途与边界 |
| --- | --- | --- |
| `product_key` | `UUID`，主键 | QA Core 内部商品键 |
| `source_system` | `TEXT`，非空 | 防止不同来源的同名/同号商品静默合并 |
| `source_product_id` | `TEXT`，非空 | 来源商品编号；当前对应 DataCo `product_id` |
| `created_at` | `TIMESTAMPTZ`，非空 | 首次被接收的系统时间 |
| `retired_at` | `TIMESTAMPTZ`，可空 | 逻辑退役，不删除历史身份 |

唯一约束为 `(source_system, source_product_id)`。换号、合并和拆分必须通过未来人工审核映射与新数据版本处理，不能通过改写本表主键解决。

### 5.2 `product_snapshot`

同一商品在某个 `data_version` 中的展示属性快照。DataCo 当前商品主表的 6 个字段在此有明确落点。

| 字段 | 类型/约束 | DataCo 对应/边界 |
| --- | --- | --- |
| `product_snapshot_id` | `UUID`，主键 | 快照内部身份 |
| `data_version_id` | 外键 → `data_version`，非空 | 属于哪个版本 |
| `product_key` | 外键 → `product`，非空 | 稳定商品身份 |
| `product_name` | `TEXT`，非空 | 当前展示名称，不替代商品身份 |
| `category_name` | `TEXT`，非空 | 当前分类展示与聚合 |
| `listed_price` | `NUMERIC`，非空 | 当前展示价格；无生效时间时不得冒充历史成交价 |
| `product_status` | `TEXT`，非空 | 来源状态，不能推断库存数量或实时在售 |
| `department_name` | `TEXT`，非空 | 部门展示与聚合 |
| `source_attributes` | 受限 `JSONB`，可空 | 只允许该 `schema_version` 白名单内的非核心属性；禁止任意 payload |
| `created_at` | `TIMESTAMPTZ` | 快照写入审计 |

唯一约束为 `(data_version_id, product_key)`。该复合唯一键也将被订单明细复合外键引用，确保订单明细在自身版本中一定有商品主数据。

### 5.3 `order_detail_fact`

当前 DataCo 的事实粒度是一行一个订单明细，因此本表是第一版所有金额、销量、订单数和商品排行的计算起点。**第一版不另建独立 `order` 表**：订单数由 `COUNT(DISTINCT source_order_id)` 计算；只有未来来源提供独立、稳定的订单头字段或状态历史时才评审新增订单表。

| 字段组 | 最小字段 | 用途与边界 |
| --- | --- | --- |
| 版本与明细身份 | `order_detail_fact_id`、`data_version_id`、`source_order_detail_id` | `source_order_detail_id` 是导入幂等键；同一版本内必须唯一 |
| 订单与商品关联 | `source_order_id`、`product_key` | 订单号属于受限业务标识，仅在私有受控页面的字段白名单场景展示；`(data_version_id, product_key)` 必须引用同版本 `product_snapshot` |
| 业务时间 | `ordered_at_local`、`business_date`、`shipped_at_local` | DataCo 时间按来源本地时间保存；`business_date=DATE(ordered_at_local)`；未知源时区不能伪称 UTC 或上海时间 |
| 订单与履约状态 | `order_status`、`is_formal_sales_status`、`payment_method`、`shipping_mode`、`delivery_status`、`actual_shipping_days`、`scheduled_shipping_days`、`source_late_delivery_risk` | `is_formal_sales_status` 必须由当前指标合同按状态确定，不能由前端输入；来源风险标志与天数不一致时都保留，不静默覆盖 |
| 数量与金额事实 | `item_quantity`、`original_unit_price`、`gross_sales_amount`、`discount_amount`、`recorded_sales_amount`、`recorded_profit_amount` | 使用 `NUMERIC`；正式销售额、销量和记录利润只使用已确认字段和正式状态范围，比例字段不能反推金额 |
| 分析维度 | `source_category_name`、`source_department_name`、`market_region`、`shipping_country`、`shipping_region` | 仅用于已授权的聚合与筛选；不将地区字段与订单/客户标识组合导出 |
| 历史来源属性 | `product_name_at_order`、`product_category_at_order`、`source_attributes` | 用于来源对照，不能静默覆盖当前商品快照；`source_attributes` 只允许字段字典批准的非核心属性 |
| 审计 | `created_at` | 数据写入时间，不是订单发生时间 |

关键约束：

- `(data_version_id, source_order_detail_id)` 唯一；不得以 `source_order_id` 或“订单 + 商品”代替明细唯一性。
- `(data_version_id, product_key)` 是到 `product_snapshot` 的复合外键；未知商品使整个候选批次不能发布。
- `item_quantity` 必须可解析为整数；金额字段必须可解析为 `NUMERIC`；正式状态集合和金额关系校验由导入合同执行。
- `pseudonymous_customer_id`、`pseudonymous_order_customer_id`、客户地址类字段和已删除的 9 个个人信息字段**不进入当前最小事实表**。未来确需某种客户分析时，必须通过单独字段准入、用途、保留期和展示边界评审，不能借 `source_attributes` 绕过。

建议的后续查询索引只围绕已知读模式：`(data_version_id, business_date)`、`(data_version_id, is_formal_sales_status, business_date)`、`(data_version_id, product_key, business_date)` 和 `(data_version_id, order_status, business_date)`。索引尚未创建，也没有性能结论。

## 6. 文档与知识版本表

原始文档、提取文本、索引和切片都留在私有文件/索引区；数据库只保存文档身份、授权、版本和可追溯引用。当前没有已授权的售后规则文档，因此相关表设计不代表 Q017 已经可答。

### 6.1 `knowledge_document` 与 `knowledge_document_version`

| 表 | 最小字段 | 作用与边界 |
| --- | --- | --- |
| `knowledge_document` | `document_id`、`document_type`、`source_name`、`authorization_scope_ref`、`created_by_user_id`、`created_at`、`retired_at` | 文档稳定身份与授权来源；文档类型仅限商品资料、规则、SOP、FAQ、字段/指标说明等已定义类别 |
| `knowledge_document_version` | `document_version_id`、`document_id`、`version_label`、`effective_from`、`effective_to`、`storage_key`、`content_sha256`、`cloud_processing_allowed`、`created_at` | 一次可追溯的内容版本；`storage_key` 是私有对象引用，不存文档正文、向量或检索片段 |

约束：同一文档的 `version_label` 唯一；同一时点只允许一个有效版本；`cloud_processing_allowed=false` 时任何云端模型、Embedding 或 Rerank 调用都必须被阻止。DataCo 本机模式下该开关应为 `false`。

### 6.2 `knowledge_base_version` 与 `knowledge_base_member`

| 表 | 最小字段 | 作用与边界 |
| --- | --- | --- |
| `knowledge_base_version` | `knowledge_base_version_id`、`version_key`、`visibility_state`、`published_at`、`index_manifest_hash`、`created_at` | 可被 RAG 查询的整套知识集合版本；索引清单只用于完整性核对 |
| `knowledge_base_member` | `knowledge_base_version_id`、`document_version_id`、`added_at` | 将某一文档版本纳入某一知识库版本；复合主键防止重复加入 |

只有已发布知识库版本中的有效、已授权文档版本可用于 `RAG_DOCUMENT` 或 `MIXED_ANALYSIS`。当前尚未创建知识库、文档记录或索引；不在本任务中建立向量表、`pgvector` 或 RAG chunk 表。

## 7. 问答执行与反馈表

### 7.1 `question_execution`

它记录“本次请求被如何处理”，不是聊天全文存档或模型训练数据。当前最小实现已在`0010_question_execution_versions`落地版本、运行模式、路由、结果码和耗时字段，并在`0011_correlation_ids`加入关联 ID；用户/认证会话关联及文档逐条证据关联仍待后续受控范围实现。

| 字段 | 类型/约束 | 用途与边界 |
| --- | --- | --- |
| `execution_id` | `UUID`，主键 | 一次持久化问答记录身份 |
| `correlation_id` | 随机 UUID，可空 | 将 API、检索、模型、数据库和导入任务受控事件关联；旧记录可为空，禁止承载业务身份 |
| `user_id` / `session_id` | 外键，可按授权结果为空 | 记录已授权请求归属；不把匿名失败请求伪装为用户行为 |
| `route_decision` | `TEXT`，非空 | 对应 `STRUCTURED_METRIC`、`RAG_DOCUMENT`、`MIXED_ANALYSIS`、`CLARIFY`、`UNAVAILABLE`、`HUMAN_CONFIRMATION` 或 `DOCUMENT_MANAGEMENT` |
| `outcome_code` / `reason_code` | `TEXT`，非空/可空 | 回答、追问、缺失事实、权限不足、人工确认或受控错误的机器可读结果 |
| `data_version_id` | 外键 → `data_version`，可空 | 结构化或混合问题使用的已发布数据版本；无结构化事实时为空 |
| `knowledge_base_version_id` | 外键 → `knowledge_base_version`，可空 | RAG 或混合问题使用的已发布知识库版本 |
| `metric_contract_version` | `TEXT`，可空 | 使用的指标/日期规则合同版本 |
| `prompt_contract_version` | `TEXT`，可空 | 实际使用的 Prompt/模板合同；未使用时显式为空 |
| `retrieval_contract_version` | `TEXT`，可空 | 实际检索/切片/排序合同；无 RAG 时显式为空 |
| `model_runtime_ref` / `model_runtime_mode` | `TEXT`，可空/非空 | 实际模型身份（若调用）与`NO_MODEL_POLICY`等运行模式；计划模型不得写入此处 |
| `safe_query_plan` | 受限 `JSONB`，可空 | 仅存结构化意图、指标、时间范围、过滤条件和排序等白名单计划，不存原始问句 |
| `answer_mode` | `TEXT`，可空 | 受控模板、本地检索、未来模型组织等实际路径；不能把计划路径写成实际调用 |
| `started_at` / `finished_at` / `latency_ms` | 时间与整数 | 执行观测；无完整问题、答案或文档片段 |

`question_execution` 禁止保存完整问题、完整回答、完整文档片段、订单/客户明细、密码、Cookie 或模型密钥。短期对话实体只存在受控会话内存，不能当作业务事实，也不通过本表永久保存。

### 7.2 `execution_document_evidence`

一条 RAG 或混合回答可以引用多个文档版本，因此采用独立关联表。

| 字段 | 类型/约束 | 用途与边界 |
| --- | --- | --- |
| `execution_document_evidence_id` | `UUID`，主键 | 证据身份 |
| `execution_id` | 外键 → `question_execution`，非空 | 所属问答 |
| `document_version_id` | 外键 → `knowledge_document_version`，非空 | 被引用的精确文档版本 |
| `citation_locator` | `TEXT`，非空 | 私有索引中的受控段落/页码定位符；不存片段全文 |
| `rank_position` | `INTEGER`，可空 | 检索排序，仅供诊断 |
| `created_at` | `TIMESTAMPTZ` | 证据记录时间 |

实现时必须校验证据文档属于该执行记录的 `knowledge_base_version_id`，且在问题对应时间点有效；不能只因为索引命中就引用未授权或已失效版本。

### 7.3 `feedback`

| 字段 | 类型/约束 | 用途与边界 |
| --- | --- | --- |
| `feedback_id` | `UUID`，主键 | 反馈身份 |
| `execution_id` | 外键 → `question_execution`，非空 | 用户评价哪一次回答 |
| `submitted_by_user_id` | 外键 → `app_user`，非空 | 当前唯一负责人 |
| `verdict` | `TEXT`，非空 | `CORRECT`、`PARTIAL` 或 `INCORRECT` 等受控结果 |
| `reason_code` | `TEXT`，可空 | 例如口径、来源、缺失事实、路由、展示或系统错误等受控原因 |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | 反馈时间 |

同一用户对同一执行最多一条当前反馈（`UNIQUE(execution_id, submitted_by_user_id)`），可更新评价但保留更新时间。第一版不保存自由文本意见；若未来确需备注，必须先定义敏感信息扫描、保留期和查看权限。

## 8. 当前与未来事实扩展合同

以下对象与项目目标有关。库存快照已由`0034_manual_inventory_snapshot_import`引入受控手动上传事实表；其余对象没有对应事实，不得插入空行或默认 0，只有得到经过授权、字段齐全的数据源后才以新迁移引入。

| 未来表 | 最低字段 | 当前路由行为 |
| --- | --- | --- |
| `inventory_snapshot_fact`（已迁移） | `data_version_id`、`source_product_id`、`snapshot_at_local`、`business_date`、`available_stock`、`locked_stock`、`in_transit_stock`；唯一键 `(data_version_id, source_product_id)`，库存均非负 | 当前仅完成接收/版本发布；未接入查询时仍为 `MISSING_INVENTORY_SNAPSHOT` |
| `refund_fact` | `data_version_id`、`refund_id`、`source_order_id`、`refund_status`、`refund_amount`、`refund_completed_at` | `MISSING_REFUND_FACTS` |
| `cost_fact` | `data_version_id`、`source_order_detail_id`、`product_key`、`cost_amount`、`cost_effective_at` | 缺成本时不得把记录利润当毛利 |
| `share_settlement_fact` | `data_version_id`、`settlement_id`、`source_order_detail_id`、`share_amount`、`settlement_status`、`settled_at`、`rule_version` | 缺结算事实时拒答分润 |
| `after_sale_case_fact` | `data_version_id`、`after_sale_id`、`source_order_id`、`product_key`、`reason_code`、`status`、`occurred_at` | 缺售后事实时拒答原因/待处理售后 |
| `live_session` 与订单关联表 | `source_system`、`source_session_id`、`live_session_id`、`started_at`、`ended_at`、`timezone`、订单明细关联键 | `NO_SESSION` 下返回 `MISSING_LIVE_SESSION_DATA` |
| `order_status_history` / `partial_cancellation_fact` | `source_order_detail_id`、`status/changed_at` 或 `cancelled_quantity/cancelled_at` | 当前只能回答状态快照，不推断历史或部分取消 |

每一张未来事实表都必须有自己的稳定业务键、更新/删除语义、日期口径、导入校验和发布版本关联；不能借现有订单状态、商品状态、负利润或记录缺失替代事实。

## 9. 关键完整性与查询门禁

| 场景 | 数据库/应用必须保证 |
| --- | --- |
| 发布新数据 | 业务事实、商品快照、校验结果和 `data_version` 在同一发布事务内可见；失败时当前已发布版本不变 |
| 结构化问答 | 只读取一个已发布、未退役的 `data_version`；由受限查询计划使用字段白名单计算 |
| RAG 问答 | 只读取一个已发布的 `knowledge_base_version`，并引用其中有效、已授权的文档版本 |
| 混合问答 | 同时记录 `data_version_id`、`knowledge_base_version_id` 和指标合同版本；数值事实与文档依据分开返回 |
| 缺失事实 | 不创建默认库存/退款/成本/分润/售后/场次值；执行记录保存 `reason_code` |
| 历史修正 | 创建新批次和新数据版本；旧版本与旧执行记录保持可追溯，不原地覆盖 |
| 文件重复 | 由 `file_sha256`、来源导出编号和批次合同识别；相同成功文件不重复累计 |
| 高风险动作 | 人工确认路由只写执行结果，不写退款、订单、库存或付款业务事实 |

## 10. 实现与验证边界

本次完成的是 PostgreSQL 的最小逻辑模型、关系、主键、核心字段、事实准入和安全边界。它为后续迁移、测试数据工厂、导入 API 和受控试运行提供约束，但不等于数据库或功能已经存在。

已在公开合成测试库实现并验证：迁移、Checkpoint、相同输入幂等、有限失败恢复及永久失败文件隔离。尚未完成：Redis/Celery/缓存的实际安装与运行、日志/告警、Prompt/模型/知识库/指标/正式数据版本发布的运行实现、Pilot 数据库账号与迁移、真实导入、正式导入进度页面、备份恢复和试运行。

导入任务状态机已固定在 [IMPORT_TASK_STATE_MACHINE.md](IMPORT_TASK_STATE_MACHINE.md)，恢复合同已固定在 [IMPORT_RECOVERY_CONTRACT.md](IMPORT_RECOVERY_CONTRACT.md)，Redis/Celery 边界已固定在 [REDIS_CELERY_BOUNDARY.md](REDIS_CELERY_BOUNDARY.md)，缓存合同已固定在 [CACHE_CONTRACT.md](CACHE_CONTRACT.md)，可观察性合同已固定在 [OBSERVABILITY_CONTRACT.md](OBSERVABILITY_CONTRACT.md)，依赖失败矩阵已固定在 [FAILURE_MATRIX.md](FAILURE_MATRIX.md)，版本合同已固定在 [VERSION_CONTRACT.md](VERSION_CONTRACT.md)，最小安全边界已固定在 [SECURITY_BOUNDARY.md](SECURITY_BOUNDARY.md)，部署/备份/恢复/回滚合同已固定在 [DEPLOYMENT_PLAN.md](DEPLOYMENT_PLAN.md)，环境隔离与安全模板已固定在 [ENVIRONMENT_CONTRACT.md](ENVIRONMENT_CONTRACT.md)。下一项建立数据库迁移和初始化管理员方式；它仍不创建数据库或 Worker。
