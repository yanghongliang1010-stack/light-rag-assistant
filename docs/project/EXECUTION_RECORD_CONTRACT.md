# QA Core 问答执行记录合同

> 状态：`implemented-synthetic-verified`
>
> 适用范围：阶段 7 的正式问答链路；公开合成演示默认不启用持久化记录。

每个已启用记录器的问答执行都会写入`question_execution`，保存随机`correlation_id`、路由、结果/原因码、数据版本、指标合同、知识库/检索合同、Prompt 合同、实际模型运行模式/引用、回答模式、起止时间与耗时。模型未实际调用时写`NO_MODEL_POLICY`，而不填写计划模型。

表中不含原始问题、完整回答、文档片段、订单/客户明细、Cookie 或密钥；执行记录也不保存短期 Memory 内容。写入已启用但失败时，服务返回`EXECUTION_RECORDING_FAILED`，不会静默返回不可追溯的正式结果。

记录器只有在本机`.env`显式设置`QA_CORE_EXECUTION_RECORDING_ENABLED=true`、配置数据库地址且已迁移到`0011_correlation_ids`后才启用。公开演示默认关闭，不能把其问答表述为已持久审计。自动测试使用 SQLite、公开合成版本标识和模型替身，未连接 Pilot 数据库或真实模型。
