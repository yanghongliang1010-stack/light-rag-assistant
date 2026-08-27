# Pi Agent Phase 6：只读 Tool Registry

> 状态：`verified-read-only-tool-contract`
>
> 完成日期：2026-08-27

## 1. 目标

将 QA Core 已有的受控查询能力收敛到`app.tool_registry.ToolRegistry`，供下一阶段 Pi Extension 按统一合同调用。注册表集中负责工具注册、获取、权限检查、参数校验、执行、稳定错误和安全日志；Agent Runtime 不再以分散的`if tool == ...`决定业务调用。

## 2. 可调用工具

| 工具 | 输入 | 范围 | 成功结果 |
| --- | --- | --- | --- |
| `query_metric` | 白名单指标、1–2 个业务日期 | 当前已发布版本、固定来源系统 | 确定性指标展示、日期、版本与来源 |
| `search_authorized_knowledge` | 问题文本 | 当前已发布且已授权的知识库 | 最高相关受控摘录、来源和知识库版本 |
| `get_product` | 商品编号 | 商品名称、价格、库存与状态 | 单个商品摘要 |
| `get_order_snapshot` | 订单编号 | 不含个人信息的订单处理字段 | 单个订单处理摘要 |

全部工具要求`ToolAccessContext(actor_role="owner", read_only=True)`；工具定义本身也拒绝注册任何写操作。

## 3. 参数与结果合同

每个工具的输入均为 Pydantic 模型，统一`extra="forbid"`。这意味着额外字段、自由 SQL、文件路径、连接信息或任何未定义参数均在执行前返回`TOOL_ARGUMENT_INVALID`。

统一`ToolResult`只包含：

```text
success
tool_name
data                 # 成功时的限定字段
error_code           # 失败时的稳定代码
```

常见错误包括`TOOL_NOT_FOUND`、`TOOL_ACCESS_DENIED`、`TOOL_NOT_AVAILABLE`、`METRIC_QUERY_UNAVAILABLE`、`AUTHORIZED_KNOWLEDGE_UNAVAILABLE`、`PRODUCT_NOT_FOUND`和`ORDER_NOT_FOUND`。不会把数据库、检索器或上游异常文本返回给 Pi。

每次执行只记录固定工具名、成功/失败和错误代码；问题、参数和结果内容不会写入日志。

## 4. 本阶段边界

Registry 目前是 QA Core 内部合同，尚未加载到 Pi 进程，未创建 Extension，未发送 Prompt，也未执行业务写操作。下一阶段才会创建最小 Pi Extension，并只注册本文件中的四个只读工具。

## 5. 验证

`tests.test_tool_registry`使用临时公开合成商品、订单、指标和授权知识库替身，覆盖：

- 四项工具合同和只读标志；
- 白名单指标与版本凭证；
- 额外参数在处理器执行前被拒绝；
- 权限拒绝、未知工具和稳定错误码；
- 商品/订单字段最小化、授权 RAG 的`top_k=1`；
- 日志不含参数或结果。

与`tests.test_tools`、`tests.test_agent_runtime`、`tests.test_api`共同回归共 37 项通过；Ruff 和差异检查通过。
