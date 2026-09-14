# 本地多 Agent 控制面合同

> 合同版本：`multi-agent-registry-v1`  
> 状态：多业务域注册表 + 固定图执行引擎已上线（阶段 13/14）；Pilot 持久化注册表  
> 部署边界：单机、单工作区、沿用 QA Core 登录

## 0. 业务域目录（阶段 14）

| 域键 | 中文标签 | 证据 Agent | 数据来源系统（公开合成） |
| --- | --- | --- | --- |
| `retail_ops` | 零售运营 | `metric-evidence` / `knowledge-evidence` | `public-synthetic` |
| `finance` | 财务 | `finance-metric-evidence` / `finance-evidence` | `public-synthetic-finance` |
| `sales_crm` | 销售 CRM | `crm-metric-evidence` / `crm-evidence` | `public-synthetic-crm` |
| `customer_service` | 智能客服 | `refund-evidence` | `public-synthetic-refund` |
| `data_analysis` | 数据分析 | `data-analysis-evidence` | 复用零售版本 |

## 1. 当前提供什么

控制面把 Agent 和固定工作流从聊天实现中分离出来，提供版本、角色、业务域、
模型策略、只读工具权限、委派权限、步骤依赖、可选步骤和超时的统一定义。
定义持久化到 PostgreSQL（草稿/发布 + 乐观并发，`0021_agent_run_trace_metadata`），
启动时按 `(key, version)` 增量补齐缺失默认行，绝不覆盖既有注册定义。

默认注册十二个角色（六零售 + 六域证据），全部 `can_write=false`：

- `coordinator`：确定性路由，可选择已登记工作流；唯一具有委派标记的角色。
- `metric-evidence` / `knowledge-evidence`：零售指标与授权知识证据。
- `evidence-guard` / `output-guard`：无工具、无模型，只做证据与输出合同校验。
- `explanation-composer`：无工具；可选已批准 Provider，当前不执行。
- `finance-metric-evidence`（`query_finance_metric`）、`finance-evidence`
  （`get_expense_snapshot`）：财务指标与报销单快照。
- `crm-metric-evidence`（`query_crm_metric`）、`crm-evidence`
  （`get_lead_snapshot`）：CRM 指标与商机快照。
- `refund-evidence`（`get_refund_snapshot`）：退款单进度快照。
- `data-analysis-evidence`（`query_metric`）：近 N 天趋势。

每个默认 Agent 同时绑定两项仓库内职责 Skill，存放在`agent_skills/<agent-key>/`。
控制面装载时校验绑定键、声明名称、UTF-8 内容和`SKILL.md`文件完整性；Studio 只展示
Skill 的中文标题、首条职责摘要、标识、内容修订摘要与仓库相对路径，不返回或展示完整正文。管理员可复制路径后在
版本控制内维护，当前页面不直接写入运行规则。Skill 细化职责、输入边界和拒答口径，
不能放宽固定图、工具白名单、权限或证据守卫；这些代码合同仍是实际执行约束。

注册表拒绝未知工具、非协调器委派、重复键、未知步骤依赖、自依赖、循环依赖、
越界超时和未知业务域。

## 2. 已登记工作流

| 工作流 | 域 | 路由 | 固定步骤 | 初始状态 |
| --- | --- | --- | --- | --- |
| `structured-evidence@v1` | retail_ops | `structured_metric` | Coordinator → Metric → OutputGuard | `draft` |
| `knowledge-evidence@v1` | retail_ops | `rag_document` | Coordinator → Knowledge → OutputGuard | `draft` |
| `mixed-evidence@v1` | retail_ops | `mixed_analysis` | Coordinator → Metric + Knowledge → EvidenceGuard → Composer? → OutputGuard | `draft` |
| `finance-metric@v1` | finance | `finance_metric` | Coordinator → FinanceMetric → OutputGuard | `draft` |
| `finance-expense-query@v1` | finance | `expense_query` | Coordinator → ExpenseSnapshot → OutputGuard | `draft` |
| `crm-metric@v1` | sales_crm | `crm_metric` | Coordinator → CrmMetric → OutputGuard | `draft` |
| `crm-lead-query@v1` | sales_crm | `lead_query` | Coordinator → LeadSnapshot → OutputGuard | `draft` |
| `refund-progress-query@v1` | customer_service | `refund_query` | Coordinator → RefundSnapshot → OutputGuard | `draft` |
| `trend-evidence@v1` | data_analysis | `trend_metric` | Coordinator → Trend → OutputGuard | `draft` |

`draft` 表示定义已通过注册校验，但不能被当作执行引擎已上线。只有通过发布端点
（Studio 或 `scripts/import_domain_fixtures.py --publish-workflows`）提升为
`registered` 后，固定图引擎才执行该路由；未匹配任何已注册工作流的既有路由继续
由 QA Core 处理（Supervisor 模式还会尝试受限只读委派）。

## 3. 本地 API

| 方法与地址 | 含义 | 是否改变状态 |
| --- | --- | --- |
| `GET /api/v1/agents/platform` | 控制面和执行面真实状态 | 否 |
| `GET /api/v1/agents` | Agent 版本与权限摘要 | 否 |
| `GET /api/v1/workflows` | 固定工作流和依赖图 | 否 |
| `POST /api/v1/workflows/{workflow_key}/publish` | 将 PostgreSQL 草稿提升为已发布版本；可携带页面读取的 `expected_row_version` | 是 |
| `POST /api/v1/agent-plans/preview` | 根据现有路由预览执行图 | 否 |

计划预览请求只接收 1 至 1000 字符的 `question`。响应不会回显问题，不包含 Prompt、
业务事实、文档正文、模型输入或密钥。`POST` 仅用于避免把问题放进 URL；它是无状态
查询，因此不要求 CSRF，但配置认证服务后仍必须登录。

示例响应边界：

```json
{
  "route_intent": "structured_metric",
  "reason_code": "STRUCTURED_DATA_REQUIRED",
  "workflow_key": "structured-evidence",
  "workflow_version": "v1",
  "execution_mode": "fixed_graph_preview",
  "steps": []
}
```

实际响应的 `steps` 会包含步骤键、Agent 键、依赖、是否必需和超时；上例省略它们仅
用于突出顶层合同。

发布端点要求登录与 CSRF。页面从工作流定义读取 `row_version` 后会将其作为
`expected_row_version` 回传；若同时有其他管理员动作更新了该草稿，存储层返回冲突而不覆盖。
未配置 PostgreSQL 的本机演示会明确返回“定义存储尚未配置”，不会假装草稿已经发布。

## 4. 安全与观测边界

- 配置认证后，四个控制面端点全部受现有登录中间件保护。
- API 指标只记录固定的 `agents` 端点组，不把 Agent 键、工作流键、问题或步骤作为标签。
- 控制面 API 本身不会执行任何工作流；只有聊天运行时显式切换到固定图或 Supervisor 后，已发布工作流才会产生只读工具调用、运行轨迹或可选模型组织。
- 定义持久化使用 PostgreSQL 草稿/发布与行版本乐观锁。Studio 可以查看当前版本、状态、依赖图与 Skill 摘要，并可发布合格草稿；Skill 正文仍在仓库版本控制中维护，页面不直接写入运行规则。
- 后续执行器必须继续使用现有只读 `ToolRegistry`，不得从控制面定义绕过工具白名单。

## 5. 后续验收门槛

D2 执行引擎只有在以下条件同时满足后，才可把平台状态从 `not_implemented` 更新为
可执行：固定图调度、步骤状态机、超时与取消、证据合同、无模型降级、运行记录、
失败/越权测试、本机 HTTP 冒烟和现有聊天兼容性回归。外部模型组织仍需独立完成
数据外发与费用审批，不能由控制面登记状态自动授权。
