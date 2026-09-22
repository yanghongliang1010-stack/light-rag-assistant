# QA Core 可观察性合同：日志、指标与告警

> 状态：`0.9-governed-time-series-pilot-verified`（结构化白名单、文件轮转、API/导入/AI 运行时指标、最小 Web Dashboard、默认关闭的 macOS 告警通道，以及 P2.5 的 PostgreSQL 安全时间序列/去重告警/人工改进候选均有公开合成回归；Pilot PostgreSQL 迁移、负责人浏览器 Gate 4 与本机就绪检查已完成。真实流量、真实告警演练与生产 SLA 仍未验证）
>
> 确认日期：2026-08-23
>
> 适用范围：当前 Mac、本机单负责人、DataCo 本地学习/试运行模式

## 1. 决策与处理责任

第一版采用**本机结构化 JSON 日志 + 本机最小指标 + macOS 原生通知通道**。不接入云日志、邮件、短信、企业微信、钉钉、Slack、PagerDuty 或其他外部通知；这些服务在当前 DataCo 模式均未获授权。macOS 通知默认关闭，只能由本机 Pilot 受控检查命令显式触发。

唯一告警处理人是**项目负责人本人**。告警只在未来 Web 状态页或本机受控运维命令中展示；Mac 关机、应用未启动或监测进程未运行时，系统不承诺主动提醒。该限制必须在后续试运行记录中明确说明。

可观察性用于定位系统、数据和流程故障，不用于记录用户对话、业务明细或评估个人表现。PostgreSQL 的业务审计记录、Redis 缓存、Celery broker 和日志文件均不是彼此的替代品。

## 2. 日志规则

### 2.1 存放、格式与级别

- 默认只输出精简 JSON 到终端。只有`QA_CORE_ENV=pilot`、`QA_CORE_LOGGING_ENABLED=true`，且`QA_CORE_LOG_ROOT`位于`QA_CORE_PRIVATE_ROOT`内时，才写入仓库外私有日志目录；缺少或越出私有根的配置会拒绝启动。
- 每条日志为一行 JSON。受控 Pilot 文件名固定为`qa-core.jsonl`，单文件达到 1 MiB 自动轮转，最多保留 14 个历史文件（即最多 15 个文件）。轮转不代表备份，不会上传、复制进 Git 或用于公开演示材料。
- 首版保留级别为`DEBUG`、`INFO`、`WARN`、`ERROR`、`SECURITY`。`DEBUG`默认关闭，且不得因此放宽字段白名单。
- 文件目录与当前日志文件尝试使用仅负责人可读写的本机权限。最长保留天数、业务审计保留、备份和删除仍属于后续部署/备份任务；在它们确定前，不得把日志复制进 Git、截图、云盘或公开演示材料。

### 2.2 所有事件的基础字段

| 字段 | 规则 |
| --- | --- |
| `timestamp` | UTC RFC 3339 时间；用于排序，不作为业务时间 |
| `level` | 五种受控级别之一 |
| `event_name` / `event_version` | 例如`query.completed` / `v1`；用于稳定聚合 |
| `service` / `component` | `api`、`router`、`analytics`、`rag`、`worker`、`db`、`redis`、`auth`或`security` |
| `environment` / `pilot_mode` | `local`与`dataco_local_only`等受控枚举，不记录本机用户名或绝对路径 |
| `request_id` | API 入口生成的随机 UUID；未经过 API 的 Worker 事件可为空 |
| `correlation_id` | 同一次导入或问答链路的随机关联 ID；不使用订单、文件名、会话或用户标识 |
| `outcome` / `reason_code` | 受控枚举，如`success`、`rejected`、`degraded`、`failed`、`MISSING_REFUND_FACTS` |
| `latency_ms` | 可选非负整数；只记录耗时 |

以下字段只在对应事件中以受控 ID/枚举出现：`route_decision`、`data_version_id`、`knowledge_base_version_id`、`metric_contract_version`、`task_id`、`batch_id`、`attempt_no`、`task_state`、`checkpoint_name`、`cache_kind`、`cache_outcome`、`dependency`、`http_status`、`error_class`、`alert_rule`、`alert_severity`和`alert_state`。这些 ID 或枚举只能作为私有本机诊断关联，不能与完整问题、原始行、文档片段或私有路径同时写入。

### 2.3 明确禁止写入

- 完整问题、完整答案、Prompt、模型输入/输出、检索片段、文档正文、Embedding、任意 SQL；
- 订单/客户/商品明细、姓名、手机号、地址、订单号、商品编号、文件名、CSV/Excel 内容、文件路径、文件 SHA-256；
- 密码、Cookie、Session、CSRF、Token、API Key、数据库 URL、HMAC 密钥、环境变量值、堆栈全文；
- Redis Key 原输入、缓存值、Celery 消息正文或 broker URL；
- 未经脱敏的异常文本。异常必须映射为`error_class`与`reason_code`，完整技术细节只在受控本机调试会话临时查看，不持久化。

## 3. 事件字典

| `event_name` | 触发时机 | 必填补充字段 | 推荐级别 |
| --- | --- | --- | --- |
| `auth.completed` | 登录、登出、会话拒绝或限流结果 | `outcome`、`reason_code`、`http_status` | `INFO`；连续拒绝由指标观察 |
| `api.completed` | 每个正式 API 请求结束 | `http_status`、`latency_ms`、`outcome` | `INFO`；5xx 为`ERROR` |
| `query.routed` | 路由决定完成 | `route_decision`、`reason_code`、`data_version_id`/`knowledge_base_version_id`（适用时） | `INFO` |
| `query.completed` | 结构化、RAG、混合、追问或拒答响应完成 | `route_decision`、`outcome`、`latency_ms`、版本/合同 ID（适用时） | `INFO`；内部异常为`ERROR` |
| `cache.accessed` | 合法缓存读/写/绕过结束 | `cache_kind`、`cache_outcome`、`latency_ms` | `INFO`，不可用降级为`WARN` |
| `import.state_changed` | 导入尝试进入任一六种状态 | `task_id`、`batch_id`、`attempt_no`、`task_state`、`checkpoint_name`（适用时） | `INFO`；`failed`为`ERROR` |
| `import.published` | `PUBLICATION_COMMITTED`与版本切换完成 | `task_id`、`batch_id`、`data_version_id`、`knowledge_base_version_id`（适用时） | `INFO` |
| `dependency.checked` | 数据库、Redis、Worker、索引或禁用模型路径的受控健康检查 | `dependency`、`outcome`、`latency_ms`、`error_class`（失败时） | `INFO`/`WARN`/`ERROR` |
| `security.boundary_blocked` | 越权、候选版本读取、未授权文档、外部服务调用或敏感日志字段被阻止 | `reason_code`、`component` | `SECURITY` |
| `alert.state_changed` | 告警打开、更新、确认或恢复 | `alert_rule`、`alert_severity`、`alert_state` | `WARN`/`ERROR`/`SECURITY` |

`UNAVAILABLE`、`CLARIFY`和`HUMAN_CONFIRMATION`是正常受控产品结果，不是系统错误；它们记录为`INFO`并通过路由指标观察，不能因为某个缺失事实重复出现就触发故障告警。

## 4. 最小指标

指标必须按低基数标签聚合。**禁止**以`request_id`、`task_id`、`batch_id`、版本 ID、用户、商品、订单、完整问题、文件名或异常原文作为指标标签。

| 指标 | 类型 | 允许标签 | 用途 |
| --- | --- | --- | --- |
| `qa_core_api_requests_total` | Counter | `endpoint_group`、`http_status_class`、`outcome` | 请求量与 4xx/5xx 趋势 |
| `qa_core_api_latency_ms` | Histogram | `endpoint_group`、`outcome` | p50/p95 延迟 |
| `qa_core_query_total` | Counter | `route_decision`、`outcome`、`reason_code_group` | 路由、拒答和降级趋势 |
| `qa_core_query_latency_ms` | Histogram | `route_decision`、`execution_mode` | 问答延迟 |
| `qa_core_import_tasks_total` | Counter | `task_state`、`outcome`、`failure_class` | 导入完成/失败趋势 |
| `qa_core_import_stage_latency_ms` | Histogram | `task_state`、`checkpoint_name` | 校验、处理、索引阶段耗时 |
| `qa_core_import_oldest_pending_seconds` | Gauge | 无 | 最老未完成导入等待时间 |
| `qa_core_worker_heartbeat_age_seconds` | Gauge | 无 | Worker 最新心跳距今秒数；无 Worker 时为未知而非 0 |
| `qa_core_dependency_ready` | Gauge | `dependency` | 数据库、Redis、Worker、索引可用性（1/0/unknown） |
| `qa_core_cache_access_total` | Counter | `cache_kind`、`cache_outcome` | 命中、未命中、绕过、不可用降级 |
| `qa_core_rag_search_total` | Counter | `result` | 授权 RAG 有来源、无来源或不可用的受控聚合 |
| `qa_core_model_runtime_total` | Counter | `outcome`、`mode` | 模型成功、失败或未配置的受控聚合 |
| `qa_core_model_tokens_total` | Counter | `token_kind` | 仅模型响应明确报告的输入/输出 Token |
| `qa_core_disk_free_bytes` | Gauge | `storage_area` | 私有数据/运行区的剩余空间；不记录路径 |
| `qa_core_security_blocks_total` | Counter | `reason_code_group`、`component` | 安全边界被阻止的次数 |

第一版不记录外部模型成本、Embedding/Rerank 成功率或第三方服务可用性：DataCo 本机模式下这些服务被明确禁用，出现“未调用”不是故障。模型 Token 仅在模型响应明确提供标准`usage.prompt_tokens`与`usage.completion_tokens`时进行进程内聚合；缺失时记为“未报告”，绝不按文本长度估算。

### 4.1 已实现的 API 指标

当前已实现本进程内`qa_core_api_requests_total`和`qa_core_api_latency_ms`等价聚合：每个 API（含兼容 API）响应完成后按固定`endpoint_group`、`http_status_class`和`outcome`计数，并累计延迟直方图；页面和静态资源不计入。端点组只能为`health`、`auth`、`chat`、`imports`、`commerce`、`system`或`other`；不使用原始 URL、请求 ID、关联 ID、用户、会话、商品或订单作为标签。

`GET /api/v1/system/metrics/api`返回进程启动以来的受控快照：请求总量、4xx/5xx 数量与比例、平均/最小/最大延迟，以及 p50/p95 所在的延迟桶上界和按固定标签聚合的计数。该接口不返回任何单次请求、业务内容或日志；快照响应自身会在响应完成后计入下一次快照。进程重启会清空此进程内窗口，当前不构成持久监控、跨进程聚合或告警；只读最小 Dashboard 仅展示该快照。

### 4.2 已实现的导入指标

当前已实现从任务数据库只读聚合的`qa_core_import_tasks_total`和`qa_core_import_oldest_pending_seconds`等价指标。成功率和失败率的分母仅为终态导入尝试（`completed + failed`），避免把正在处理或等待中的任务误算为失败；重试按独立尝试计数。`queue_depth`仅统计状态为`pending`的任务，作为数据库记录的等待队列深度代理；`validating`、`processing`和`indexing`单列为活跃任务，不能当作 Redis broker 深度。

`GET /api/v1/system/metrics/imports`仅在已配置导入任务数据库时返回状态计数、终态成功/失败率、等待深度、活跃数和最老`pending`任务从进入该状态开始的等待秒数。它不查询导入文件、文件名、路径、任务/批次 ID、失败码、错误原文或业务事实；无`pending`任务时最老等待时间为`null`，无终态尝试时两项比例均为`0.0`。当前没有 Redis 队列长度、Worker 心跳、持久指标、跨进程聚合或告警；只读最小 Dashboard 会在该服务未配置时显示受控空状态。

### 4.3 已实现的 AI 运行时指标

`GET /api/v1/system/metrics/ai`返回本进程启动以来的受控聚合：完成问答数和其中降级数；正式授权 RAG 与混合分析链路的检索数、无来源数和不可用数；模型成功、按`local`/`external`/`other`固定类别划分的失败数、未配置数；模型明确上报的输入/输出 Token 及“有报告/未报告”次数；以及`embedding_vector`和短时`query_response`两类缓存各自的命中、未命中和汇总命中率。无结果率的分母仅为已完成的授权 RAG 搜索；RAG 不可用单列，不会误算为无结果。降级按最终回答带有受控`degraded_reason`计数。

模型失败不存储提供商异常、问题、回答、模型原文或密钥；Token 只有在上游响应的标准`usage`字段同时为非负整数时才计入，其他成功调用只增加“未报告”次数。缓存快照通过`cache_by_kind`区分向量与短时响应缓存；总命中率只描述当前进程的这两类聚合访问，不能代表 Redis、浏览器、数据库、跨进程文档检索缓存、真实模型节省金额或生产命中率。Redis 缓存尚未接入，因此不会伪造 Redis 命中率。

AI 指标快照不返回问题、答案、文档片段、缓存键、请求/关联 ID、模型响应或成本；进程重启会清空窗口。它不是持久监控、跨进程聚合、告警或真实模型调用证明；只读最小 Dashboard 不会改变这些边界。

### 4.4 已实现的最小 Dashboard

Web 页面`/#dashboard`提供服务总览、数据导入和 AI 质量三个手动刷新的最小面板；它们只读取本节前三个既有快照接口和健康接口。没有时间序列或持久化数据时，页面不绘制趋势图，也不会用“0”代替无样本/未配置；导入数据库缺失时显示“未配置”，向量缓存无访问时显示“暂无访问”。页面不写入业务数据、不轮询、不连接外部可视化服务，也不创建告警。

三类看板的字段来源、分母、空状态、禁止字段与使用顺序见 [DASHBOARD_CONTRACT.md](DASHBOARD_CONTRACT.md)。当前只有静态/合成自动验证，浏览器流程仍需在本机原生环境复验。

### 4.5 P2.5 持久安全时间序列与人工闭环

`0028_operational_observability`新增三张只保存受控元数据的表：

- `operational_metric_point`：Agent、工作流、Tool、发布或系统维度的固定计数；SQL Agent 运行记录与这些计数同一事务写入。允许的指标仅包括运行/失败/降级/步骤/工具调用、反馈分类和发布健康计数。
- `operational_alert`：固定规则`ERROR_BUDGET_EXHAUSTED`与`RELEASE_HEALTH_FAILED`的去重键、状态、计数、确认人与恢复时间。告警没有问题、业务对象或工具参数。
- `operational_improvement_candidate`：反馈或发布健康生成的分类候选、回归标签、发布风险与人工状态。它不保存反馈正文，也不生成评测题或修改发布版本。

管理员端点为`/api/v1/admin/observability/*`：趋势读取、错误预算评估、告警确认、候选查看和状态流转。`include_in_baseline`只在候选已经人工`approve`后由服务端装载当前`eval-*`引用完成；客户端不能提供或伪造基线引用。该动作只记录“已确认进入哪个基线”，实际评测样例仍必须通过代码审查和既有 G1-G7 门禁。

当配置 PostgreSQL 并完成`0028`迁移时，持久化实现标记为`postgresql_persisted`；`QA_CORE_TESTING=true`和无数据库的 Mock 明确使用`mock_ephemeral`，进程重启即清空。不能把 SQLite 测试、Mock 或本机 API 回归描述为 Pilot PostgreSQL、生产监控、SLA、真实流量或真实告警演练。

## 5. 告警规则与初始阈值

阈值是第一版的保守起点，必须在至少一次真实本机试运行、一次导入和一次故障演练后复核；它们不是 SLA、可用性承诺或性能结论。

| 规则 | 触发条件 | 严重级别/首次处理时限 | 处理人和第一动作 |
| --- | --- | --- | --- |
| `DB_UNAVAILABLE` | `qa_core_dependency_ready{dependency=db}=0` 持续 2 分钟 | P1 / 15 分钟内 | 项目负责人：停止新导入与写入，确认当前已发布版本与数据库进程状态；不手工改业务数据 |
| `DISK_CRITICAL` | 私有运行区剩余空间低于 5 GiB 或低于 5%，持续 1 分钟 | P1 / 15 分钟内 | 项目负责人：停止上传与导入，检查受控运行/备份目录；不删除原始数据或备份，需另行批准 |
| `IMPORT_FAILED` | 导入聚合中的失败尝试数至少为 1 | P2 / 当日处理 | **已实现本机通知候选**；绑定`RB-IMPORT-FAILED-V1`，项目负责人：查看受控失败环节与处理建议，按恢复合同决定新尝试或新批次 |
| `IMPORT_PENDING_STUCK` | `pending`等待任务至少为 1，且最老等待至少 30 分钟 | P2 / 当日处理 | **已实现本机通知候选**；绑定`RB-IMPORT-PENDING-STUCK-V1`，项目负责人：核对 Worker、Redis 与任务状态；不直接把状态改为完成 |
| `WORKER_STALE` | 有活跃导入且 Worker 心跳超过 5 分钟未更新 | P2 / 当日处理 | 项目负责人：确认 Worker 进程和 broker，再按恢复/失败合同处理 |
| `REDIS_DISPATCH_BLOCKED` | 有`pending`任务且 Redis 不可用持续 5 分钟 | P2 / 当日处理 | 项目负责人：保留`pending`记录，恢复 broker 后重投同一`task_id`；不创建重复批次 |
| `API_5XX_BURST` | 10 分钟内 API 5xx 达到 3 次 | P3 / 下次使用前处理 | 项目负责人：按`request_id`关联受控日志，确认依赖与最近变更；不从日志寻找敏感内容 |
| `SECURITY_BOUNDARY_BLOCK` | 任一`security.boundary_blocked`涉及候选数据读取、未授权文档、外部发送或敏感字段写日志 | P1 / 立即处理 | 项目负责人：停止相关入口，保留受控事件元数据，先检查权限/配置；不复制可疑内容 |

不会设置以下告警：当天没有新 DataCo 数据、RAG 无结果、库存/退款不可回答、外部 LLM/Embedding/Rerank 不可用、单次缓存未命中或单次登录失败。这些在当前范围内要么是已知业务边界，要么只应由指标观察，不能制造无价值告警。

## 6. 告警状态与最小处理流程

未来告警状态仅可为`open`、`acknowledged`、`resolved`。去重键为`alert_rule + component + local_scope`，不包含业务标识或原始内容；同一未恢复事件只保留一个打开告警。连续两次正常评估后才自动标记`resolved`，避免瞬时波动反复开关。当前 macOS 通道尚未实现该状态机或去重，因此只定义并测试了候选规则，未启用持续监控。

两条已实现候选的具体处理步骤、恢复确认与唯一负责人见 [ALERT_RUNBOOKS.md](ALERT_RUNBOOKS.md)。项目负责人每次处理按以下顺序：

1. 在本机状态页或受控命令查看告警规则、时间、组件、受控错误类别和关联 ID；
2. 确认已发布版本仍可查询，候选/失败批次仍不可查询；
3. 只按相应合同执行恢复（导入恢复、缓存降级或后续依赖失败 Runbook），不得手改任务状态、业务事实或原始文件；
4. 记录`acknowledged`、采取的动作和`resolved`时间；需要删除数据、恢复备份、修改生产配置或启用外部服务时必须单独确认。

依赖故障的更细分级、降级答案和恢复步骤由紧接着的“依赖失败矩阵”任务补充；本合同不替代该矩阵。

## 7. 验证边界与下一项

本次已以合成自动测试验证：文件日志只接收白名单元数据、敏感问题/答案/密钥不会落盘，且小阈值下会轮转并限制历史文件数量；API 指标按固定低基数标签汇总，4xx/5xx 比例和延迟直方图可通过只读快照查看；导入指标能从公开合成任务表计算终态成功/失败率、等待深度和最老等待时间；AI 指标能区分授权 RAG 无结果/不可用、最终回答降级、固定模型失败类别、原样 Token 上报状态与 embedding 向量缓存命中；Web 看板能展示这三类安全快照并在无样本/未配置时保持受控空状态；默认关闭的 macOS 通道能从导入聚合生成两条受控通知候选。没有创建真实 Pilot 日志目录，没有读取真实数据，也没有接入 Redis broker 深度、Worker 心跳、持久指标、跨进程监控、告警状态、定时评估、持续通知或故障演练。

数据库、Redis、Worker、Embedding、Rerank 与 LLM 的依赖失败矩阵已固定在 [FAILURE_MATRIX.md](FAILURE_MATRIX.md)；它引用本合同的事件、指标和告警规则，且不把当前禁用的外部服务误报为已运行依赖。版本合同已固定在 [VERSION_CONTRACT.md](VERSION_CONTRACT.md)，安全边界已固定在 [SECURITY_BOUNDARY.md](SECURITY_BOUNDARY.md)，部署/备份/恢复/回滚合同已固定在 [DEPLOYMENT_PLAN.md](DEPLOYMENT_PLAN.md)，环境隔离与安全模板已固定在 [ENVIRONMENT_CONTRACT.md](ENVIRONMENT_CONTRACT.md)。macOS 通道、启用条件、规则和未实现边界见 [ALERT_CHANNEL_CONTRACT.md](ALERT_CHANNEL_CONTRACT.md)。下一项为数据库、Redis、Worker、模型和向量检索的超时与有限重试。
