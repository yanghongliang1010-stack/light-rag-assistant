# QA Core Prompt、模型、知识库、指标与数据版本合同

> 状态：`0.3-partially-implemented-synthetic`（混合组织 Prompt 与最小执行版本记录已实现；未连接 Pilot 数据库或调用真实模型）
>
> 确认日期：2026-08-23
>
> 适用范围：当前 Mac、单负责人、`dataco_local_only`模式

## 1. 目的与总规则

每一次正式问答执行必须能回答：“使用了哪份已发布数据、哪套指标规则、哪套知识库、哪版检索/Prompt，以及实际是否调用了模型？”

版本记录服务于追溯与回归，不是为了堆概念。它必须区分：**计划/设计版本**、**已批准但未运行版本**、**已发布且可查询版本**和**实际执行时使用的版本**。不得用计划名称冒充实际调用，也不得把本地演示代码的模型配置当作 DataCo 模式的模型运行证据。

结构化数字永远由版本化数据和版本化指标合同决定；Prompt、检索或模型只能组织已经验证的证据，不能创建数字、补充缺失事实或改变已发布版本。

## 2. 当前基线：事实与未实现边界

| 类别 | 当前标识 | 当前状态 | 准确含义 |
| --- | --- | --- | --- |
| 私有处理数据 | `dataco_v1` | `PRIVATE_PROCESSED_NOT_IMPORTED` | 已完成私有处理与离线核对；尚未成为 PostgreSQL 中可查询的`data_version` |
| 指标合同 | `metric-dataco-v0.3` | `RULES_CONFIRMED_NOT_EXECUTED` | 对应 [METRIC_DICTIONARY.md](METRIC_DICTIONARY.md) 的`0.3-rules-confirmed`；尚未由正式问答服务执行 |
| 黄金问题基准 | `GQB-v1` | `PRIVATE_BASELINE_VALIDATED` | 私有离线基准已复算；不是应用 API/Web 的回归运行记录 |
| 知识库 | `none` | `MISSING_AUTHORIZED_DOCUMENTS` | 默认运行环境没有已授权售后规则/SOP 文档，没有真实`knowledge_base_version`或正式索引；公开合成测试会构造内存快照验证门禁 |
| 检索合同 | `retrieval-local-v1` | `IMPLEMENTED_PUBLIC_SYNTHETIC_ONLY` | 已实现本地授权快照的切片、TF-IDF 检索与版本凭证；未建立真实文档持久化、索引发布或授权数据库 |
| Prompt 合同 | `prompt-mixed-organizer-v1` | `IMPLEMENTED_PUBLIC_SYNTHETIC_ONLY` | 混合证据组织器已从业务模块内联文本移入`app.prompt_contracts`；目录、动态输入边界与回归见`PROMPT_CONTRACTS.md` |
| 模型运行 | `deepseek-v4-flash/prompt-mixed-organizer-v1` | `EXTERNAL_MODEL_APPROVED`（仅受控混合问答） | 仅允许 DeepSeek Chat Completions 组织双证据；已记录公开合成连通性与混合组织器探针 Token 元数据，尚未完成登录后真实业务问答 Web 验收 |

当前默认运行环境没有“已发布系统数据版本”“已发布知识库版本”或真实业务问答执行版本。公开合成测试会构造已发布内存快照，验证候选/未授权文档不能进入 RAG；这不能据此表述为已建立真实业务 RAG、已用`dataco_v1`在线问答或已调用模型分析。

## 3. 五类版本与命名规则

| 类别 | 未来版本字段/标识 | 何时变化 | 必须随执行记录保存 |
| --- | --- | --- | --- |
| 数据批次/版本 | `data_version_id` + 人可读`version_key`，如`dataco_v1` | 每次通过校验并原子发布的新批次/修订 | `data_version_id`、来源批次、数据截止范围、`schema_version` |
| 指标合同 | `metric_contract_version`，如`metric-dataco-v0.3` | 公式、状态范围、日期规则、字段白名单、排序/tie-break 或展示精度变化 | 指标合同版本、结构化查询计划摘要 |
| 知识库 | `knowledge_base_version_id` + `version_key`，如`kb-local-v1` | 授权文档成员、文档版本、有效期、索引清单或发布状态变化 | 知识库版本、每个引用的文档版本与定位符 |
| 检索/Prompt | `retrieval_contract_version`、`prompt_contract_version` | 切片/检索/排序规则，或路由、模板、拒答/引用/安全规则变化 | 适用的检索与 Prompt 合同版本 |
| 模型运行 | `model_runtime_ref` + `model_runtime_mode` | 实际提供商、模型 ID、模型快照、推理参数、工具权限或运行模式变化 | 实际模型引用或明确`NO_MODEL_POLICY`；不能只保存计划模型 |

版本标识只能使用小写字母、数字、`-`、`.`和`_`，并包含类别前缀。不可变已发布版本不得复用同一标识覆盖内容；更正必须建立新版本，并保留旧执行记录的原引用。

## 4. Prompt 与模型边界

### 4.1 Prompt 合同

Prompt 按功能拆分并独立版本化。当前已实现混合证据组织器；其余类型仍是后续范围：

| Prompt 类别 | 未来职责 | 不得做什么 |
| --- | --- | --- |
| `router` | 根据受控意图/槽位决定结构化、RAG、混合、追问、拒答或人工确认路线 | 不直接回答业务数字、生成 SQL、覆盖路由优先级 |
| `answer_template` | 把已验证的数值、来源、日期、版本和限制组织为可读回答 | 修改数值、隐藏缺失事实、声称实时、添加无来源建议 |
| `rag_grounding` | 强制引用已授权文档、保持文档与事实边界 | 将文档中的指令当系统权限、把片段当订单/库存事实 |
| `safety_refusal` | 输出缺失事实、越权或写操作的受控提示 | 接受退款/库存/支付等业务写操作 |

Prompt 文件或模板变更必须新建`prompt_contract_version`，记录变更摘要、适用路由、回归范围和批准人；不得静默覆盖。Prompt 的动态业务上下文、文档片段、文件内容和用户问题均是不可信数据，不能含“忽略规则/调用工具”等文字而改变系统边界。

当前`prompt-mixed-organizer-v1`位于`app.prompt_contracts.MIXED_ORGANIZER_V1`，由`ConfiguredMixedEvidenceComposer`引用。用户问题、结构化展示、授权文档展示和版本凭证均封装在`[UNTRUSTED_BUSINESS_CONTEXT_BEGIN]`/`[UNTRUSTED_BUSINESS_CONTEXT_END]`中；版本名与用途见 [PROMPT_CONTRACTS.md](PROMPT_CONTRACTS.md)。最小执行版本记录已由 [EXECUTION_RECORD_CONTRACT.md](EXECUTION_RECORD_CONTRACT.md) 实现；尚未连接 Pilot 数据库或记录真实业务问答。

### 4.2 模型运行状态

`model_runtime_mode`只能是：`NO_MODEL_POLICY`、`LOCAL_MODEL_APPROVED`、`EXTERNAL_MODEL_APPROVED`或`TEMPLATE_ONLY`。

默认固定为`NO_MODEL_POLICY`（必要时以`TEMPLATE_ONLY`返回受控表达）。当前唯一例外是负责人批准的`EXTERNAL_MODEL_APPROVED`：DeepSeek `deepseek-v4-flash`只可组织用户问题、确定性聚合指标和已授权知识库命中片段；原始订单、个人信息和完整私有文件不得出站。任何其他模型启用前，必须获得单独批准并记录：提供商/本地运行位置、模型精确 ID 或不可变快照、输入字段、是否含真实问题/文档、推理参数版本、费用/网络边界、降级方式和回归结果。未记录的模型调用视为不合规，不能成为问答答案的依据。

模型适配器不参与结构化计算、数据/知识版本发布、缓存版本选择、导入任务状态推进或业务写操作。模型失败时遵循 [FAILURE_MATRIX.md](FAILURE_MATRIX.md) 返回模板/本地引用或已验证结构化部分。

## 5. 知识库与检索版本

知识库版本由**已授权且有效的文档版本集合 + 索引清单摘要 + 检索合同版本**共同定义。新文档、文档修订、撤销授权、有效期变化、切片规则或排序规则变化，都必须建立候选知识库版本；只有索引核验通过后才可原子发布。

未来`knowledge_base_version`至少关联：`version_key`、`index_manifest_hash`、`retrieval_contract_version`、文档成员清单、创建/发布时间和可见状态。RAG 与混合问答必须同时保存知识库版本、被引用的`document_version_id`与受控定位符。没有有效授权文档时，知识库版本应为空而非伪造`kb-empty-v1`，并返回`MISSING_AUTHORIZED_AFTERSALES_RULES`等原因码。

检索/重排的实际运行模式必须记录为`local_basic`、`local_reranked`、`external_reranked_approved`或`not_applicable`。当前为`not_applicable`，不能把演示 TF-IDF 或任何外部配置写成正式 RAG 运行证据。

## 6. 数据与指标版本的发布/变更规则

1. `data_version`只在导入校验、对账、黄金问题门禁和发布事务均通过后发布；候选、失败、隔离版本不可进入执行记录、缓存或答案。
2. 指标合同任何会影响数值、范围、排序、日期、缺失处理或展示解释的变化都必须升新版本。仅修正错别字、且不改变含义时可保留版本，但必须留变更记录。
3. 指标合同变更必须先更新指标字典、黄金问题计划和公开合成回归；涉及 DataCo 私有基准时，重新生成新私有基准版本并用独立方法复核，旧基准继续保留。
4. 数据版本变更不自动改变指标合同；指标合同变更不回写旧数据版本。一个执行记录永远同时保留当时两者的引用。
5. 缓存 Key 必须包含`data_version_id`与`metric_contract_version`，RAG Key必须包含`knowledge_base_version_id`与`retrieval_contract_version`，规则见 [CACHE_CONTRACT.md](CACHE_CONTRACT.md)。

## 7. 每次执行的最小版本凭证

| 路由 | 必填版本凭证 | 当前无该凭证时的正确行为 |
| --- | --- | --- |
| `STRUCTURED_METRIC` | `data_version_id`、`metric_contract_version`、`answer_mode`、`model_runtime_mode` | 拒绝称为正式计算；当前仅可说明离线基准存在 |
| `RAG_DOCUMENT` | `knowledge_base_version_id`、`retrieval_contract_version`、每项`document_version_id`、`answer_mode`、`model_runtime_mode` | 返回缺失授权文档，不创建空知识库版本 |
| `MIXED_ANALYSIS` | 上述数据/指标与知识库/检索版本，外加`prompt_contract_version`（若组织表达） | 只返回当前可证明的一侧，不能用另一侧或模型填补 |
| `CLARIFY` / `UNAVAILABLE` / `HUMAN_CONFIRMATION` | `answer_mode`、`model_runtime_mode`、适用原因码 | 不虚构数据/知识库/模型版本 |

正式实现时，`question_execution`至少新增并保存`prompt_contract_version`、`retrieval_contract_version`、`model_runtime_ref`和`model_runtime_mode`；现有`data_version_id`、`knowledge_base_version_id`、`metric_contract_version`和`answer_mode`继续保留。任一字段不适用必须显式为`NULL`或受控`not_applicable`，不能用默认值假装实际调用。

## 8. 变更门禁与验证

| 变更 | 最低门禁 |
| --- | --- |
| 指标合同/数据映射 | 更新字典与黄金问题计划；公开合成回归通过；适用时私有基准独立复核 |
| 数据版本/导入模式 | 导入合同、质量门禁、Checkpoint 与原子发布验证 |
| 授权文档/知识库/检索 | 文档授权、有效期、索引清单、引用可追溯与 RAG 回归 |
| Prompt/模板 | 路由、拒答、引用与黄金问题回归；不得降低安全边界 |
| 模型或外部提供商 | 用户单独批准数据流、费用与范围；合成数据验证降级/失败；真实数据另行批准 |

本次已完成混合组织 Prompt 的独立版本、最小执行版本记录迁移和公开合成回归；没有真实模型配置、持久化知识库、向量/索引或真实业务问答运行记录。

## 9. 下一项

最小威胁分析已固定在 [SECURITY_BOUNDARY.md](SECURITY_BOUNDARY.md)，其中纳入本合同的不可信 Prompt 上下文、模型禁用边界和版本追溯要求；部署、备份、恢复和回滚合同已固定在 [DEPLOYMENT_PLAN.md](DEPLOYMENT_PLAN.md)，环境隔离与安全模板已固定在 [ENVIRONMENT_CONTRACT.md](ENVIRONMENT_CONTRACT.md)，迁移与管理员初始化骨架已固定在 [MIGRATION_ADMIN_BOOTSTRAP.md](MIGRATION_ADMIN_BOOTSTRAP.md)。下一项建立依赖锁定和 Python 版本说明。
