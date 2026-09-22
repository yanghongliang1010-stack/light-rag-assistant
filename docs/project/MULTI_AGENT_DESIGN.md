# QA Core 受控多 Agent 设计

> 状态：`d1-historical-design`（本文件保留 2026-09-09 的设计依据；当前实现与验证状态以 [企业级执行基线](ENTERPRISE_MULTI_AGENT_EXECUTION_BASELINE.md)、[最终文档与数据验收](FINAL_DOCUMENTATION_AND_DATA_ACCEPTANCE.md) 和 `STATUS.md` 为准）
>
> 最近核对：2026-09-15
> 当前控制面：13 Agent / 9 工作流 / 26 Skill / 11 个只读 Tool；固定 DAG、Guard、受控 Composer、发布门禁与本机浏览器 Gate 4 均已有分层证据。默认运行时仍可由配置选择，任何真实业务数据外发仍须逐次批准。

## 1. 目标与非目标

### 目标

在一个经营问答请求同时涉及指标事实、授权规则和解释文本时，明确拆分职责，
使每一项事实都能回到已有的确定性指标或授权知识库证据，而不是依赖一个模型
自行判断、检索、计算和生成。

### 首阶段非目标

- 不直接复制云端多租户 SaaS；先建设单机、单工作区的本地 Agent 产品。
- D1 不允许动态创建或递归派生 Agent；后续 Supervisor 也必须限制委派深度。
- 不开放任意 SQL、文件、Shell、网络、数据库写入、退款、改价、库存或订单操作。
- 不取代现有认证、路由、`ToolRegistry`、结构化指标服务、授权 RAG、导入 Worker
  或版本记录。
- 不把 Agent 间对话、完整问题、原始订单、完整授权文档、Cookie 或密钥写入日志。
- 不默认调用外部模型；不通过 Pi sidecar 外发授权知识库正文。

## 2. 推荐架构

```mermaid
flowchart LR
    U[已登录 Web 用户] --> API[FastAPI /api/v1/chat]
    API --> C[协调器 Coordinator\n确定性路由与执行计划]
    C --> M[指标证据 Agent\n只读 query_metric]
    C --> K[知识证据 Agent\n只读授权 RAG]
    M --> B[不可变 EvidenceBundle]
    K --> B
    B --> V[证据守卫 Agent\n确定性合同校验]
    V -->|完整且允许组织| S[解释组织 Agent\n可选、无工具]
    V -->|缺失或不允许| L[本地证据回答]
    S --> G[最终输出守卫\n来源、版本、降级校验]
    L --> G
    G --> R[统一 AssistantResult]
    R --> API
```

协调器是确定性代码而非自由规划模型：它沿用当前路由决策和权限检查，只选择
预先定义的执行图。指标与知识证据可并行取得；是否组织为自然语言、以及最终
是否降级，由证据合同决定。

## 3. Agent 角色与最小权限

| 角色 | 职责 | 可调用能力 | 明确禁止 |
| --- | --- | --- | --- |
| `Coordinator` | 认证后按既有路由生成固定执行计划，分配超时与关联 ID | 现有路由决策、会话低风险偏好 | 模型规划、业务计算、数据读取、写入、动态派生 Agent |
| `MetricEvidenceAgent` | 获取结构化指标、公式、数据版本和日期范围 | `query_metric` 的受控计划 | SQL、表/列名、任意数据版本、模型计算或解释 |
| `KnowledgeEvidenceAgent` | 取得已发布且已授权资料的命中片段、来源和知识库版本 | `search_authorized_knowledge` | 未发布/未授权资料、完整文档导出、外发给 Pi sidecar |
| `EvidenceGuard` | 校验路由所需证据、版本、来源、缺失原因与数据域 | 只读 `EvidenceBundle` | 补造事实、调用工具、调用模型、修改回答正文 |
| `ExplanationComposer` | 仅用已通过校验的最小证据组织面向用户的解释 | 无工具；可选已批准模型 Provider | 再检索、再计算、调用工具、生成无证据数字/来源、写操作 |
| `OutputGuard` | 将结果映射为既有 `AssistantResult`，检查来源/版本/降级合同 | 只读最终草稿与 `EvidenceBundle` | 改写事实、隐藏失败、补充新结论 |

其中 `MetricEvidenceAgent`、`KnowledgeEvidenceAgent` 和两个 Guard 都应首先以
Python 进程内受控组件实现；只有 `ExplanationComposer` 可能使用模型。这样即使
模型不可用，系统仍能返回已验证的本地证据或稳定拒答。

## 4. 固定执行图

| 当前路由 | 执行图 | 成功条件 | 失败/降级 |
| --- | --- | --- | --- |
| 结构化指标 | Coordinator → Metric → OutputGuard | 指标证据、公式、数据版本齐全 | 返回现有指标不可用原因，不调用模型 |
| 授权知识库 | Coordinator → Knowledge → OutputGuard | 已发布授权命中、来源、知识库版本齐全 | 返回授权资料不可用/无命中原因，不调用模型 |
| 混合分析 | Coordinator → Metric + Knowledge → EvidenceGuard → Composer? → OutputGuard | 两类证据及各自版本齐全 | 缺任一证据时不组织经营结论；模型失败时返回本地双证据 |
| 商品/订单只读查询 | Coordinator → 既有只读工具 → OutputGuard | 受控字段与来源齐全 | 使用现有稳定原因码 |
| 系统信息/高风险/条件不清 | 既有本地处理，不进入多 Agent 图 | 当前路由合同满足 | 现有追问、拒答或转人工 |

`Composer?` 表示可选步骤：默认关闭。启用前必须同时满足现有模型 Provider
配置门禁、数据外发审批、预算限制和该路线的证据校验。

## 5. Agent 间数据合同

Agent 不交换自由自然语言消息，只交换版本化、可校验的数据结构。建议新增
`multi-agent-evidence-v1` 合同，核心字段如下：

```text
ExecutionPlan
  request_id, correlation_id, session_id
  route_decision, allowed_steps, deadline_ms

EvidenceBundle
  contract_version, route_decision
  metric_evidence?       # 现有公式、日期范围、数据版本、来源批次
  rag_evidence?          # 现有来源、检索合同、知识库版本
  tool_events[]          # 仅工具名、成功/失败、稳定原因码、耗时
  unavailable_reason?    # 现有稳定原因码

ComposedDraft
  answer_text, answer_mode, cited_evidence_kinds
  model_runtime?         # 只记录 Provider/模型/Prompt 版本，不记录密钥或正文

VerifiedResult
  AssistantResult + evidence_contract_version + execution_mode
```

日志与持久化执行记录只能使用固定元数据，例如路线、角色名、步骤结果、耗时、
模型是否调用、工具名、原因码和版本标识；不能保存以上结构中的问题、文档片段、
业务数值或回答正文。

## 6. 安全、数据外发与故障边界

1. 所有角色继承现有登录、会话、CSRF（仅状态变更接口）、数据版本和授权检查；
   本设计不新增身份或租户模型。
2. 所有工具保持只读且在 Python `ToolRegistry` 执行。Pi Extension 即使被复用，
   也只能通过现有 Unix Socket 调用同一白名单，不获得数据库、文件或网络权限。
3. `ExplanationComposer` 仅可使用已批准的 Provider。对于外部模型，输入最小化为
   用户问题、确定性聚合结果和已明确允许外发的授权命中片段；原始订单、个人信息、
   完整私有文件和密钥永久禁止外发。Pi 的知识库正文外发仍保持关闭，除非另获审批。
4. 单次请求总截止时间建议 20 秒：本地证据步骤各最多 3 秒、模型组织最多 12 秒；
   不自动重试模型，不进行失败后的隐式双运行。
5. 任一非模型证据步骤失败即停止相关执行图并返回稳定原因码；模型失败仅在双证据
   已取得时降级为本地证据回答。不会把缺失数据解释成 0 或由模型猜测。
6. 任何未来写操作都必须走独立人工确认工作流，不能加入本设计的 Agent 或工具集合。

## 7. 运行与观测

- 功能开关（设计值）：`QA_CORE_MULTI_AGENT_ENABLED=false`；仅在显式设为 `true`
  且完成下列验收后允许选择该执行图。
- 默认运行时：`QA_CORE_AGENT_RUNTIME=qa_core`；多 Agent 首版应作为该运行时内部的
  受控编排，而不是把默认 Web 问答切换到 Pi。
- 关联：复用 API 的 `request_id`/`correlation_id`；每一步另有随机 `step_id`，不作为
  用户、会话、业务对象或缓存键。
- 指标：步骤耗时、步骤失败率、证据完整率、模型组织率、模型降级率、工具名和稳定
  原因码。禁止把问题、答案、资料正文、订单字段或完整模型输出作为指标标签。
- 执行记录：沿用现有版本化记录能力，增加执行图版本和角色结果摘要；仍不保存正文。

## 8. 实施阶段与验收

| 阶段 | 内容 | 验收与边界 |
| --- | --- | --- |
| D0（已完成） | 本设计、数据合同、失败矩阵和测试矩阵评审 | 仅文档，未新增运行时、模型调用或数据外发 |
| D1（进行中） | 版本化 Agent/Workflow Registry、只读控制面 API、计划预览，以及后续 `EvidenceBundle`/Guard | 公开合成单元与契约测试；不得改变默认聊天结果 |
| D2 | 结构化、知识库、混合三条固定执行图；本地证据降级 | 临时 SQLite/本机 HTTP 冒烟；无外部模型 |
| D3 | 可选 Composer 接入已批准 Provider | 先确认外发字段、模型、费用上限；公开合成探针与失败降级验证 |
| D4 | Web 显示执行模式、来源、版本和降级 | 新浏览器会话验收；不等同于真实数据 Pilot |
| D5 | 受控 Pilot 试运行 | 负责人单独确认数据域、费用、观测和回退；保留使用记录 |

至少应覆盖以下自动测试：错误路由不启动任何角色、结构化路线不调用 RAG/模型、
知识路线不调用指标工具、混合路线缺一项证据不调用 Composer、模型异常不丢失本地
证据、未授权资料无法进入 Bundle、未知工具/角色/事件被拒绝、日志与执行记录不含
正文，以及 `QA_CORE_MULTI_AGENT_ENABLED=false` 时现有 API 响应保持兼容。

## 9. 当前决定

本设计选择“受控工作流式多 Agent”，而不是 Supervisor 自由规划或 Agent 之间的
多轮对话。这样能为混合经营问答带来更清楚的责任与证据链，同时保持 QA Core 的
单负责人、单业务单元、只读事实、可回退与可审计边界。

负责人已确认进入本地多 Agent 产品方向。D1 首次仍只建设控制面、计划预览和
结构化/授权知识库/混合三条只读路线，不新增外部数据域或写操作；执行引擎、
持久化管理和 Agent Studio 按 `TASKS.md` 阶段 13 后续任务推进。
