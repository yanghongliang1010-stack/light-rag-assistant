# Pi Agent Phase 12：受控业务单轮回合

> 状态：`first-business-turn-verified`
>
> 更新日期：2026-09-09

## 目标

在 Phase 8（工具桥）、Phase 10（只读工具探针）与 Phase 11（外部模型单轮调用）分别验证后，把三件套组装为一次**真实业务单轮回合**：Pi 收到问题 → DeepSeek 模型自主决定调用 Extension 声明的只读工具 → 工具经 Unix Socket 桥接由 Python ToolRegistry 在已发布数据上执行 → 模型基于工具结果组织回答 → Python 校验事件收敛并返回回答。

## 负责人确认边界（2026-09-09）

- 外发数据域：仅允许 `uci`（UCI Online Retail II，CC-BY 4.0 公开数据集）与 `public_synthetic`。DataCo 域、授权知识库正文、账号信息与缺数据问题一律不外发。
- 形态：最小真实单轮回合（受控 CLI），暂不接入浏览器或聊天 API 默认运行时。
- 费用：`deepseek-v4-flash` 按实际 Token 计费，回合预期远低于 `$0.05`，以 Provider 账单为准。

## 实施边界

- 新 sidecar：`pi-runtime/scripts/rpc-business-turn-gateway.mjs`。只接受固定字段请求 `{id, type: business_single_turn, outbound_domain, question}`；调用方不能注入系统提示、工具清单或任意字段。Pi 以单轮、无会话、无内置工具、显式 QA Core Extension、`thinking=off` 启动；回答正文只出现在进程输出，不落盘、不入日志。
- Python 门禁：`PiRpcGateway.run_business_turn`——模型配置与 ToolRegistry 缺失、域不在白名单、问题为空或超 1000 字符时拒绝；回合事件经 `PiTurnTrace` 白名单校验（工具名必须在 Registry 注册、`tool_execution_end` 必须带布尔 `isError`、必须收敛到 `agent_settled`）。
- 受控入口：`scripts/run_pi_business_turn.py --domain uci|public_synthetic --question "..."`，只读工具结果来自 Python 端已发布数据。
- 回归：sidecar 静态契约与回合门禁（`tests/test_pi_business_turn_contract.py`，7 项），全量 332 项通过（1 跳过）。

## 本机真实回合结果（2026-09-09）

问题（uci 域）：`2009-12-01 与 2009-12-02 的销售额分别是多少？哪一天更高？`

- Pi 自主调用 `query_metric` 1 次，`tool_execution_end` 成功（0 失败），事件收敛 `agent_start → tool_execution_start → tool_execution_end → agent_end → agent_settled`。
- 模型回答：2009-12-01 销售额 55,853.97；2009-12-02 销售额 63,941.43；12-02 更高，高 8,087.46（约 14.48%）。
- 独立复核：对已发布 UCI 版本用确定性服务分别复算两日销售额为 55,853.9700 与 63,941.4300，差值与变化率一致——回答数字与已发布数据完全一致。

## 发现项（改进留档）

1. **币种表述（根因定位并已修复，2026-09-09）**：两次真实回合模型都把金额表述为“元”。定位根因后发现**不是模型猜测**：QA Core 确定性渲染模板对金额硬编码了“元”字（`_format_metric_value` 返回 `… 元`），Pi 只是照抄工具结果。已修复：指标凭证从来源批次声明读取币种（`import_batch.currency`，UCI 的 10 个批次已登记 `GBP`），`MetricEvidence.currency` 与 API 响应新增该字段，渲染模板对金额只输出数字或来源声明币种、不再硬编码“元”。第三轮回合同问题复跑：模型正确输出 `55,853.97 GBP`/`63,941.43 GBP`，数字仍与独立复算一致。回合系统提示中的“不得声称单位/币种”约束保留（对无声明来源仍有效）。
2. 本回合只验证了 `query_metric` 工具路径；`get_product`、`search_authorized_knowledge`、`get_order_snapshot` 的真实回合未执行。
3. 未接入浏览器、聊天 API 的 `pi` 运行时选择；默认 `qa_core` 运行时不变。

## 下一阶段条件

是否进入多工具回合、知识库域回合（需单独确认授权文档正文外发）、浏览器入口或默认运行时切换，均需负责人按专项规范确认数据域、Prompt 范围与费用边界后启动。
