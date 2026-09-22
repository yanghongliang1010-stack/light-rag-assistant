# QA Core 第一版最小正式架构与数据流

> **当前实现核对（2026-09-15）：** 以下主体是阶段 3 的架构决策记录，保留当时的设计与取舍，不应再把其中“未实现”表述当作当前运行状态。当前 Pilot 已具备登录、PostgreSQL、Redis、Worker、导入、RAG、可观察性与本地多 Agent 控制面；实际运行范围、缓存和未验证边界以 [最终运行档案](FINAL_OPERATION_PROFILE.md)、[最终文档与数据验收](FINAL_DOCUMENTATION_AND_DATA_ACCEPTANCE.md) 和 `STATUS.md` 为准。

## 文档状态

- 版本：`1.2-confirmed`
- 确认日期：2026-08-23
- 适用范围：一个负责人账号、一个店铺或直播业务单元、当前 Mac 本机试运行
- 当前证据：架构图、组件职责、查询路由、最小表结构、导入状态机、恢复合同、Redis/Celery 边界、缓存合同、可观察性合同、依赖失败矩阵、版本合同、最小安全边界与部署/备份/恢复/回滚合同已完成；数据库、Redis、Worker、登录 Web、导入链路和日志系统尚未实现

## 1. 本次设计结论

第一版采用单机、单体 API 加单独 Worker 的最小架构：浏览器通过本机 Web 入口访问 API；普通问答同步返回；文件校验、导入、文档解析和索引交给异步 Worker；数据库是唯一业务事实来源；RAG 只回答授权文档；模型只能组织已经验证的证据，不能产生或修改业务数字。

正式关系型数据库已选定为 PostgreSQL 16，选型理由与本机、安全边界见 [DATABASE_SELECTION.md](DATABASE_SELECTION.md)，最小表关系见 [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md)。Redis 已选为 Celery 的本机 broker，Celery 已选为导入 Worker 框架；具体职责见 [REDIS_CELERY_BOUNDARY.md](REDIS_CELERY_BOUNDARY.md)。所有图中组件都不代表已经安装或运行。

## 2. 目标数据流图

实线表示第一版计划中的正常数据流；虚线表示受条件控制或当前禁止的路径。所有组件都只能在当前 Mac 本机运行并绑定`127.0.0.1`；私有数据不进入 Git、普通日志或第三方服务。

```mermaid
flowchart TB
    classDef existing fill:#e8f3ff,stroke:#2563eb,color:#172554;
    classDef planned fill:#fff7e6,stroke:#d97706,color:#451a03;
    classDef private fill:#ecfdf5,stroke:#059669,color:#064e3b;
    classDef disabled fill:#fef2f2,stroke:#dc2626,color:#7f1d1d,stroke-dasharray: 5 5;

    Browser[项目负责人本机浏览器]
    Web[登录、问答、导入、状态和反馈页面<br/>计划实现]
    API[FastAPI API<br/>现有演示基础，正式接口待实现]
    Auth[认证与会话服务<br/>计划实现]
    Router[问答路由与回答编排<br/>计划实现]
    Analytics[受控结构化分析服务<br/>确定性计算]
    RAG[本地 RAG 与知识服务<br/>授权文档检索]
    Memory[短期会话实体与偏好<br/>非业务事实]
    DB[PostgreSQL 16<br/>计划实现，唯一业务事实来源]
    Files[私有文件区<br/>incoming / processed / quarantine]
    Queue[Redis<br/>broker + 版本化只读缓存]
    Worker[Celery Worker<br/>计划实现]
    Index[本地知识索引<br/>计划实现]
    Model[模型适配器<br/>未选择；DataCo 外部调用禁用]
    Logs[本机结构化日志、指标与告警入口<br/>计划实现]
    Response[带来源、日期、公式、版本和限制的响应]

    Browser -->|F1：仅本机访问| Web
    Web -->|F1：认证、问答、上传、状态、反馈| API
    API --> Auth
    API --> Router
    Router -->|F2：指标问题| Analytics
    Analytics -->|只读事实与已发布 data_version| DB
    Router -->|F3：文档问题| RAG
    RAG -->|授权文档与 kb_version| Index
    Router -->|低风险实体和偏好| Memory
    Analytics -->|数字、公式、来源| Response
    RAG -->|引用片段、来源、版本| Response
    Router -->|含糊、缺失或高风险动作| Response
    Router -.仅在已授权且有证据时组织表达.-> Model
    Model -.不得直接读取业务事实或写入数据.-> Response
    Response --> API
    API --> Web

    API -->|F4：先登记 batch_id，文件只存私有区| Files
    API -->|F4：只投递 task_id| Queue
    Queue -->|F5：领取任务| Worker
    Worker -->|读取私有文件、校验和隔离| Files
    Worker -->|候选版本、Checkpoint、行数| DB
    Worker -->|文档切分与索引任务| Index
    Worker -->|F5：校验和对账后原子发布 data_version / kb_version| DB

    API -->|F6：受控元数据与 request_id| Logs
    Worker -->|F6：批次、步骤、错误类别和耗时| Logs
    Router -->|F6：路由、降级和版本| Logs
    DB -->|F6：连接与发布结果元数据| Logs

    class Browser,API existing;
    class Web,Auth,Router,Analytics,Memory,DB,Queue,Worker,Index,Logs,Response planned;
    class Files,RAG private;
    class Model disabled;
```

## 3. 两条主链路

| 链路 | 同步/异步 | 输入 | 输出 | 不能做什么 |
|---|---|---|---|---|
| F1—F3 问答链路 | 同步 | 已登录用户的问题、短期实体上下文、已发布版本 | 数字或文档证据、来源、日期、公式、版本和限制 | 不读取候选批次，不执行订单、退款、库存或支付写操作 |
| F4—F5 导入链路 | 异步 | 受控文件、`batch_id`、`task_id`和批次清单 | 校验结果、Checkpoint、候选版本、发布或隔离结果 | 不把文件内容放进消息体，不让未完成数据进入查询 |
| F6 可观察性链路 | 异步/旁路 | `request_id`、批次 ID、版本、阶段、耗时和错误类别 | 本机日志、最小指标和后续告警输入 | 不记录完整问题、答案、订单明细、文档原文、密钥或私有路径 |

### 3.1 同步问答链路

1. 浏览器先经登录和会话校验进入 API；当前只有一名预置负责人账号，尚未实现该能力。
2. 路由器把问题分为结构化指标、RAG 文档、混合、含糊/缺失或高风险动作。
3. 结构化问题只能由分析服务对**已发布**的`data_version`做受控查询和确定性计算。销售额、销量、利润、比例和时间对比不能由模型猜测。
4. RAG 只检索已授权的商品资料、指标说明、售后规则、FAQ 和 SOP，并返回来源和`kb_version`。
5. 混合问题先获得结构化数字与文档证据，再允许模型适配器组织措辞；没有授权模型时返回受控模板或检索式回答。
6. 回答必须包含数据时间范围、来源、公式或拒答原因、`data_version`和`kb_version`（适用时）。

### 3.2 异步导入链路

1. API 原子创建导入批次、文件清单和`import_task`记录，生成`batch_id/task_id`，并把原始上传文件放入私有文件区；消息队列只接收`task_id`。
2. Worker 在私有区执行格式检查、字段映射、脱敏确认、稳定键验证、去重、对账和索引。
3. `import_task`按`pending → validating → processing → indexing → completed/failed`推进；每一步将状态、行数和错误类别写入受控记录。Checkpoint、重试与恢复粒度已固定在 [IMPORT_RECOVERY_CONTRACT.md](IMPORT_RECOVERY_CONTRACT.md)，实际 Worker 仍待后续实现。
4. 任一硬校验失败时文件进入隔离状态，当前正式版本保持不变。
5. 全部校验、黄金问题回归和对账通过后，Worker 原子发布`data_version`和相关`kb_version`，随后才允许缓存或索引更新。

## 4. 组件职责与边界

| 组件 | 为什么需要 | 保存/处理什么 | 不负责什么 | 当前状态 |
|---|---|---|---|---|
| 浏览器与 Web 页面 | 让负责人以真实用户方式登录、上传、问答和查看状态 | 登录 Cookie、表单和展示结果 | 业务计算、文件解析、绕过登录 | 页面未实现 |
| FastAPI API | 提供同一台 Mac 上的受控入口 | 请求校验、授权、`request_id`、同步响应和任务投递 | 长时间导入、最终业务事实存储 | 现有 Swagger 演示基础；正式接口未实现 |
| 认证与会话服务 | 保护上传和查询入口 | 管理员身份、会话生命周期 | 多租户、公开注册或复杂组织权限 | 未实现 |
| 问答路由与编排 | 防止模型直接猜数字 | 意图、问题边界、已验证证据组合 | 任意 SQL、业务写操作、长期事实记忆 | 现有规则路由仅支持模拟数据；正式路由未实现 |
| 结构化分析服务 | 计算可核对业务指标 | 白名单查询、公式、时间范围、数据版本 | RAG、任意数据库写入、模型自由生成 SQL | 未实现 |
| PostgreSQL 16 | 保留用户、批次、任务、事实、版本、执行和反馈的可追溯状态 | 已发布与候选版本、任务状态、业务事实、审计元数据 | 原始文件唯一副本、向量平台或日志全文存储 | 逻辑表结构与状态机已定义；项目尚未配置、未创建表或接入 |
| 私有文件区 | 保留原始、处理、隔离和导出文件 | 本机私有文件、文件指纹和错误说明 | Git 数据目录、公开样例、消息内容 | 已建立，尚未接入应用 |
| Redis | 让耗时导入脱离 Web 请求，并加速版本化只读结果 | Celery broker 中的`task_id`消息；受限结构化结果、商品属性或 RAG 候选引用缓存 | 原始文件、密钥、长期业务事实、唯一任务账本、前端状态来源、会话和候选版本数据 | 职责已选定，未安装 |
| Celery Worker | 执行可恢复的`INGEST_AND_PUBLISH`导入与索引任务 | 校验、转换、去重、入库、索引、Checkpoint；遵循恢复合同 | 普通聊天主链路、公开网络调用、数据库事实来源 | 已选定框架，未实现 |
| 本地 RAG 与知识索引 | 让规则、说明和 SOP 有来源可查 | 授权文档、分段、检索结果、`kb_version` | 销售额、库存、成本和退款等结构化事实来源 | 本地 TF-IDF 演示存在；正式私有知识库未实现 |
| 模型适配器 | 在证据齐备时组织自然语言解释 | 已批准的最小上下文和受控输出 | 数字计算、事实写入、工具越权、绕过拒答 | 现有外部模型代码与 DataCo 模式隔离；当前禁用 |
| 短期 Memory | 支持“这个商品/昨天”等低风险指代 | 会话实体、日期范围和展示偏好 | 库存、销量、金额、规则或当前业务事实 | 演示版进程内 Memory 存在；正式边界未实现 |
| 日志、指标与告警入口 | 发现故障并支持复盘 | 关联 ID、耗时、状态、版本、错误类别与低基数聚合 | 业务明细、完整问答、私有文档、密钥、外部通知 | 合同已定义，未实现 |

## 5. 数据与安全边界

1. 私有原始文件、处理版、运行数据库、索引和备份都在仓库外的私有目录；公开仓库只放代码和纯合成样例。
2. API 只绑定`127.0.0.1`。不开放局域网、公网、域名、反向隧道或端口转发。
3. 当前 DataCo 模式禁止调用外部 LLM、Embedding、Rerank、云数据库、云备份和通知服务。图中的模型适配器和云端路径不是当前可用能力。
4. 结构化查询只能读取已发布版本；候选、失败和隔离批次不可查询。
5. Redis 消息只携带`task_id`；原始文件、业务行、密码、Cookie、Token 和 API Key 不得进入消息或日志。
6. Memory 可以存短期实体和偏好，但绝不能当作库存、金额、成本、分润或规则的事实来源。
7. 退款、支付、取消、改地址和库存调整一律转人工；第一版不提供对应写接口。

## 6. 现有演示代码与目标架构的关系

当前仓库已有 FastAPI、规则路由、本地 TF-IDF、进程内 Memory 和 JSON 模拟商品/订单。这些证明公开演示版的局部能力，不等于本架构的下列组件已经实现：登录页面、持久化数据库、异步 Worker、Redis、真实数据导入、私有知识索引、结构化日志或受控试运行。

`docs/project/EXECUTION_PLAN.md`中出现的 PostgreSQL 曾是早期推荐候选；现已由 [DATABASE_SELECTION.md](DATABASE_SELECTION.md) 确认为正式本机关系型数据库，其逻辑表合同见 [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md)。Redis 与 Celery 的长任务边界已在 [REDIS_CELERY_BOUNDARY.md](REDIS_CELERY_BOUNDARY.md) 固定；Redis 的版本化只读缓存边界已在 [CACHE_CONTRACT.md](CACHE_CONTRACT.md) 固定；日志、指标和本机告警边界已在 [OBSERVABILITY_CONTRACT.md](OBSERVABILITY_CONTRACT.md) 固定；各依赖的失败与降级边界已在 [FAILURE_MATRIX.md](FAILURE_MATRIX.md) 固定；Prompt、模型、知识库、指标和数据批次版本边界已在 [VERSION_CONTRACT.md](VERSION_CONTRACT.md) 固定。

## 7. 本任务的验证与未验证边界

### 已验证

- 图中包含浏览器、API、关系型数据库、Worker、Redis、RAG、模型和日志，并标出私有文件区、同步/异步分界和当前禁用的外部模型路径。
- 每个组件都记录了职责、保存内容、不负责的范围和当前实现状态。
- 数据流明确规定：正式查询只读已发布版本，消息只传`task_id`，外部模型在 DataCo 模式禁用，日志不含私有原文。

### 未验证

- 未安装或运行数据库、Redis、Worker、登录 Web、导入 API、索引、模型适配器或日志系统。
- 未创建任何数据库表、迁移、Checkpoint 执行记录、缓存 Key、API 合同、告警、备份、恢复演练或部署。
- 本文是设计和文档审计证据，不代表本地 API、浏览器或真实数据导入已经运行。

## 8. 后续任务衔接

问题应走结构化计算、授权 RAG、混合分析、追问、不可用或人工确认的边界已固定在 [QUERY_ROUTING_CONTRACT.md](QUERY_ROUTING_CONTRACT.md)。PostgreSQL 16 已被选为正式关系型数据库，最小表结构已固定在 [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md)，导入任务状态机已固定在 [IMPORT_TASK_STATE_MACHINE.md](IMPORT_TASK_STATE_MACHINE.md)，恢复合同已固定在 [IMPORT_RECOVERY_CONTRACT.md](IMPORT_RECOVERY_CONTRACT.md)，Redis/Celery 长任务边界已固定在 [REDIS_CELERY_BOUNDARY.md](REDIS_CELERY_BOUNDARY.md)，缓存合同已固定在 [CACHE_CONTRACT.md](CACHE_CONTRACT.md)，可观察性合同已固定在 [OBSERVABILITY_CONTRACT.md](OBSERVABILITY_CONTRACT.md)，依赖失败矩阵已固定在 [FAILURE_MATRIX.md](FAILURE_MATRIX.md)，版本合同已固定在 [VERSION_CONTRACT.md](VERSION_CONTRACT.md)，最小安全边界已固定在 [SECURITY_BOUNDARY.md](SECURITY_BOUNDARY.md)，部署/备份/恢复/回滚合同已固定在 [DEPLOYMENT_PLAN.md](DEPLOYMENT_PLAN.md)，开发/测试/Pilot环境合同及安全模板已固定在 [ENVIRONMENT_CONTRACT.md](ENVIRONMENT_CONTRACT.md)；下一项建立数据库迁移和初始化管理员方式。
