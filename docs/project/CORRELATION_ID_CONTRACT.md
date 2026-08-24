# 关联 ID 合同

## 目的

关联 ID 是一次问答或导入链路的随机 UUID，用于将 API、受控日志、问答执行记录、
导入任务、Worker、检索与模型组织事件关联起来。它不包含用户、会话、订单、商品、
文件名或任何业务含义。

## 传播规则

1. API 中间件为每个请求生成 `request_id` 与独立 `correlation_id`，并把后者返回为
   `X-Correlation-ID`。
2. 问答服务在该上下文内记录路由、检索、模型组织和数据库执行记录；
   `question_execution.correlation_id` 保存同一 ID。
3. 导入接收接口把该 ID 写入 `import_task.correlation_id`；Celery 消息仍只允许传
   `task_id`。Worker 读取任务记录后重新绑定同一 ID；恢复尝试沿用原任务 ID。
4. 非 API 的合成测试或受控命令可生成新的随机 ID，不能伪造或从输入文本提取 ID。

## 数据保护

日志只保留随机关联 ID 和已批准的枚举/内部 ID；不得与完整问题、答案、文件名、
路径、业务明细、Cookie、Token 或密钥一起记录。关联 ID 不是指标标签，也不能用于
跨用户、跨店铺或外部系统画像。

## 验证边界

自动测试验证上下文隔离、API 头、问答执行记录、导入持久化及恢复传播。未连接
Pilot PostgreSQL、Redis、真实 Worker、真实文档或模型；因此不构成真实运行链路证据。
