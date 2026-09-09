# 本地多 Agent 控制面合同

> 合同版本：`multi-agent-registry-v1`  
> 状态：D1 控制面可验证，工作流执行引擎尚未实现  
> 部署边界：单机、单工作区、沿用 QA Core 登录

## 1. 当前提供什么

控制面把 Agent 和固定工作流从聊天实现中分离出来，提供版本、角色、模型策略、
只读工具权限、委派权限、步骤依赖、可选步骤和超时的统一定义。当前只支持查询与
计划预览，不创建运行记录，也不调用 Agent、工具、模型、数据库或知识库。

默认注册六个角色：

- `coordinator`：确定性路由，可选择已登记工作流；唯一具有委派标记的角色。
- `metric-evidence`：只允许 `query_metric`。
- `knowledge-evidence`：只允许 `search_authorized_knowledge`。
- `evidence-guard`：无工具、无模型，只负责证据合同校验。
- `explanation-composer`：无工具；登记为可选已批准 Provider，当前不执行。
- `output-guard`：无工具、无模型，只负责最终输出合同校验。

所有 Agent 的 `can_write` 固定为 `false`。注册表拒绝未知工具、非协调器委派、
重复键、未知步骤依赖、自依赖、循环依赖和越界超时。

## 2. 已登记工作流

| 工作流 | 路由 | 固定步骤 | 当前状态 |
| --- | --- | --- | --- |
| `structured-evidence@v1` | `structured_metric` | Coordinator → Metric → OutputGuard | `draft` |
| `knowledge-evidence@v1` | `rag_document` | Coordinator → Knowledge → OutputGuard | `draft` |
| `mixed-evidence@v1` | `mixed_analysis` | Coordinator → Metric + Knowledge → EvidenceGuard → Composer? → OutputGuard | `draft` |

`draft` 表示定义已通过注册校验，但不能被当作执行引擎已上线。未匹配以上三类的
既有路由会返回 `existing_qa_core_handler`，继续由当前 QA Core 逻辑处理。

## 3. 本地 API

| 方法与地址 | 含义 | 是否改变状态 |
| --- | --- | --- |
| `GET /api/v1/agents/platform` | 控制面和执行面真实状态 | 否 |
| `GET /api/v1/agents` | Agent 版本与权限摘要 | 否 |
| `GET /api/v1/workflows` | 固定工作流和依赖图 | 否 |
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

## 4. 安全与观测边界

- 配置认证后，四个控制面端点全部受现有登录中间件保护。
- API 指标只记录固定的 `agents` 端点组，不把 Agent 键、工作流键、问题或步骤作为标签。
- 当前接口不会执行任何工作流，所以不会产生工具调用、模型费用或业务数据访问。
- 控制面定义来自代码内版本化默认注册表，尚未接入 PostgreSQL 草稿/发布、乐观锁或 UI 编辑。
- 后续执行器必须继续使用现有只读 `ToolRegistry`，不得从控制面定义绕过工具白名单。

## 5. 后续验收门槛

D2 执行引擎只有在以下条件同时满足后，才可把平台状态从 `not_implemented` 更新为
可执行：固定图调度、步骤状态机、超时与取消、证据合同、无模型降级、运行记录、
失败/越权测试、本机 HTTP 冒烟和现有聊天兼容性回归。外部模型组织仍需独立完成
数据外发与费用审批，不能由控制面登记状态自动授权。
