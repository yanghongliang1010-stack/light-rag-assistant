# QA Core 结构化日志与 Request ID 合同

> 状态：`0.2-implemented-synthetic-verified`（JSON 日志、HTTP 中间件、文件轮转和 API 指标进程内 ASGI 回归已通过）
> 确认日期：2026-08-23
> 范围：公开演示 API 的最小受控日志，不包含正式 Pilot 日志文件或告警

## 1. 请求 ID

API 中间件为每个请求生成新的 UUID v4，并通过响应头`X-Request-ID`返回。客户端提交的同名头不会被回显或沿用，避免把任意外部字符串当作内部关联 ID。当前 ID 只用于关联受控日志；不作为用户、订单、文件、会话、数据版本或权限凭据。

## 2. JSON 日志白名单

每行日志只包含：`timestamp`、`level`、`event_name`、`event_version`、`service`、`component`，以及可选的`request_id`、`route_template`、`http_method`、`http_status`、`outcome`、`reason_code`、`latency_ms`和`environment`。

中间件只使用路由模板（如`/api/v1/orders/{order_id}`），不使用原始 URL；因此不记录路径参数、查询参数、订单号、商品号、文件名或客户端输入。日志器会丢弃未在白名单中的元数据，包括`question`、`answer`、异常正文、文件路径、Cookie、密钥和连接串。

## 3. 当前事件

| 事件 | 何时记录 | 受控字段 |
| --- | --- | --- |
| `request.completed` | HTTP 处理器返回响应 | 请求 ID、方法、路由模板、状态码、结果、耗时 |
| `request.failed` | 未处理异常离开中间件 | 请求 ID、方法、路由模板、失败结果、耗时；不记录异常正文或堆栈 |

默认日志只输出到当前进程的标准错误流；显式 Pilot 私有配置可启用 JSONL 文件、轮转与文件数量保留。API 请求总量、4xx/5xx 比例和延迟直方图同时在进程内按固定低基数标签聚合，可通过`GET /api/v1/system/metrics/api`查看安全快照；不包含任意请求或业务明细。持久指标、跨进程监控和告警仍受 [OBSERVABILITY_CONTRACT.md](OBSERVABILITY_CONTRACT.md) 与 [SECURITY_BOUNDARY.md](SECURITY_BOUNDARY.md) 约束。

## 4. 验证与边界

隔离`.venv`已安装`httpx==0.28.1`。自动测试已验证：服务端生成 UUID、忽略客户端提供 ID、响应头可见、结构化字段可解析，问题/答案等非白名单字段不会进入 JSON，文件日志可轮转且 API 指标只使用固定低基数标签。完整 196 项单元测试均通过。该测试是进程内 ASGI 回归，不通过 TCP 监听，不读取真实数据、不调用外部 AI、数据库、Redis 或 Worker。
