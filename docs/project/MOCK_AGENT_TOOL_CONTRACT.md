# 本地 Mock Agent Tool 合同

> 状态：`verified-public-synthetic-external-turn`

## 目的与范围

该模式用于在不读取 Pilot 数据、不写入任何业务系统的前提下，验证 Agent 的只读工具链。所有业务工具都读取仓库内、已标注为 `public-synthetic` 的固定夹具：

- `data/products.json` 与 `data/orders.json`：商品与订单；
- `data/examples/qa_core_product_performance_public_synthetic.json`：商品级经营快照；
- `data/examples/qa_core_minimal_public_example.json`：零售指标；
- `data/examples/qa_core_finance_expenses_public_synthetic.csv`：报销；
- `data/examples/qa_core_crm_leads_public_synthetic.csv`：CRM；
- `data/examples/qa_core_refunds_public_synthetic.csv`：退款。

`QA_CORE_MOCK_SYSTEM_ENABLED=true` 只能与 `QA_CORE_ENV=dev` 或 `test` 同用；Pilot、生产和未声明环境会以 `MOCK_SYSTEM_ENVIRONMENT_FORBIDDEN` 拒绝启动。

若要在**同一个已登录 Pilot 页面**验证工具链与 PostgreSQL 轨迹，可单独设置
`QA_CORE_PILOT_MOCK_TOOLS_ENABLED=true`。该开关只允许 `QA_CORE_ENV=pilot`：保留管理员认证、
Supervisor 和 PostgreSQL 审计，业务工具改读同一套公开合成夹具。页面会明确标识为
`Pilot 工具 Mock`，不应误解为真实业务数据；它也不会创建 Mock 体验账号或写入业务数据。

Pi 依赖 `pi-runtime/.nvmrc` 声明的 Node `24.19.0`（最低 `22.19.0`）。网关会优先使用已安装的 nvm 对应版本；首次本机准备可通过 nvm 安装该版本，随后运行 `scripts/preflight.sh` 核验。

## 运行路径

```text
POST /api/v1/chat
  -> Pi Agent（真实 DeepSeek 单轮，可选）
  -> 本机 Unix Socket Tool Bridge
  -> ToolRegistry（参数、角色、只读白名单）
  -> MockSystemServices（仓库内公开合成夹具）
  -> 工具结果回到 Pi Agent
  -> ChatResponse（模型回答 + tool_names + agent_runtime）
```

真实模型模式允许 `QA_CORE_AGENT_RUNTIME=pi` 配合两种公开合成边界：开发/测试环境的
`QA_CORE_MOCK_SYSTEM_ENABLED=true`，或 Pilot 的
`QA_CORE_PILOT_MOCK_TOOLS_ENABLED=true`。后者保留管理员认证、PostgreSQL 审计和本机运行，
但模型和工具只接触仓库内公开合成数据，绝不读取 Pilot 导入批次、真实业务文件或写工具。
同一 Mock 浏览器会话的下一轮最多携带三轮长度受限且显式标记为不可信的短期历史，仅用于理解指代；
持久层只保留实体、任务、工具和展示偏好，不保存问题、回答或模型逐字思维链。

当用户仅输入一个编号时，网关会先从最近一轮助手明确列出的编号选项中确定性匹配对应内容，再提交给 Pi；不能匹配时不猜测。页面根据`resolved_question`变化显示“本次已将简短续问与上一轮选项合并处理”。

需要用户补充选择时，固定系统提示要求模型给出最多三个明确编号选项，并说明可直接回复编号；不得只输出无选项的“请具体说明”。

“你是什么模型”“你能做什么”等系统信息由本地确定性路由直接回答，不调用工具或模型；这是为了避免为非业务事实强行调用无关工具。通用常识、日常解释与闲聊允许 Pi 直接回答，并标为`answer_mode=pi_general_chat`，不得声称来自业务数据或知识库。涉及业务事实的 Pi 回合仍要求至少一次受控 Mock 工具调用。商品经营策略问题（例如“P1001 怎么卖得更好”）是独立`product_analysis`意图：Pi 必须依次调用`get_product`和`get_product_performance`。任一工具缺失、未调用或失败时，Pi 回合会被拒绝并转本地受控链；本地链只会说明缺失字段，或基于两份实际结果给出受限建议，不会把商品目录当作销量、转化或推广效果分析。

若 Pi sidecar、Provider 或受控回合发生可恢复失败，Mock Web 不直接将整次问答返回为 503：运行时优先转回同一份 Supervisor 固定图与只读 Mock Tool，保证商品、报销、商机和退款等已登记事实仍可正确回答；仅当该固定图不适用时才退回既有 QA Core 本地受控链。响应标记为`answer_mode=pi_local_fallback`、`model_runtime_mode=FALLBACK_LOCAL`及`degraded_reason=PI_RUNTIME_UNAVAILABLE`。页面必须展示“外部模型暂时不可用，已切换到本地受控问答”，不得伪称模型调用成功。单轮 Pi 默认最多等待 35 秒（可配置上限 60 秒）；这个回退不重试模型，不增加额外模型费用。

## 受控工具与样例

| 工具 | 本地样例 | 预期公开合成值 |
| --- | --- | --- |
| `get_product` | `P1001` | 轻羽降噪耳机 |
| `get_product_performance` | `P1001` | 2026-01-14 至 2026-01-15 已支付 14 件，5586.00 CNY |
| `get_order_snapshot` | `ORD-10001` | 运输中 |
| `query_metric` | `sales_amount`, `2026-01-14` | 190.00 CNY |
| `query_finance_metric` | `expense_amount`, `2026-01-15` | 1610.00 CNY |
| `query_crm_metric` | `pipeline_amount`, `2026-01-15` | 43000.00 CNY |
| `get_expense_snapshot` | `EXP-10001` | 已报销，860.00 |
| `get_lead_snapshot` | `LEAD-10001` | 已确认，25000.00 |
| `get_refund_snapshot` | `RFD-10001` | 退款完成，110.00 |

## 验证分层

1. 无网络单测：`tests.test_mock_system`覆盖十个工具；`tests.test_service`和`tests.test_pi_rpc_gateway`覆盖商品资料、商品经营快照和双工具门禁。
2. 无网络 HTTP 烟测：`scripts.run_mock_agent_tool_e2e` 以 Supervisor 执行固定公开问题，验证 API、Agent、ToolRegistry、Mock 数据和响应字段；不调用模型服务。
3. 无网络 Pi 合同测试：`tests.test_pi_rpc_gateway` 使用受控 sidecar 响应，验证模型回答、工具轨迹和 Mock 环境门禁的转换；不调用模型服务。
4. 真实模型烟测：`scripts.run_mock_llm_agent_e2e` 只发送固定公开问题 `公开合成报销单 EXP-10001 的状态和金额是什么？`，需负责人明确批准一次 DeepSeek 调用并在本机环境配置密钥。

第 1、2 层通过不等于第 3 层已完成；浏览器端验证也需单独执行。

真实模型脚本仅在当前进程未提供`DEEPSEEK_API_KEY`时读取本仓库`.env`中的该单项，
绝不输出、记录或写回密钥；其他运行边界变量必须由调用命令显式指定。

## 手动体验

运行`zsh scripts/start_mock_llm_web.sh`后，打开`http://127.0.0.1:8012/`即可体验；
该进程强制使用`test + mock + pi`配置，不接管或修改 Pilot。需要业务执行的提问会产生一次
DeepSeek 调用费用，但所有工具返回仍是公开合成假数据；系统信息由本地受控说明回答。通用问答会调用模型但不调用业务工具。完成后运行
`zsh scripts/stop_mock_llm_web.sh`停止服务。

## 2026-09-10 验证记录

经负责人确认费用后，`python -m scripts.run_mock_llm_agent_e2e`完成一次真实
`deepseek/deepseek-v4-flash`调用。固定公开问题命中`get_expense_snapshot`，Pi 事件
完整收敛为`agent_start → tool_execution_start → tool_execution_end → agent_end → agent_settled`，
工具成功且 HTTP `POST /api/v1/chat`返回 200。响应标记为`agent_runtime=pi`、
`answer_mode=pi_mock_tool_assisted`和`data_mode=mock_public_synthetic`，并验证回答含公开
夹具数值。该记录只证明一次公开合成外部模型回合；不代表 Pilot、真实业务数据或浏览器
交互已验收。
