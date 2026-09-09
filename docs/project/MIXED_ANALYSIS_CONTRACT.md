# QA Core 混合分析证据编排合同

> 状态：`implemented-configurable-model`
>
> 适用范围：阶段 7 的混合问题；默认不配置模型，模型调用必须由本机配置明确开启。

## 固定顺序

`MixedAnalysisService`只接受受控结构化指标服务和授权 RAG 服务，并严格按下面顺序执行：

1. 执行结构化指标查询，取得金额/比例、公式、日期和数据版本凭证。
2. 仅在第一步成功后，检索已发布且已授权的文档快照，取得来源、分数、文档版本和知识库版本。
3. 将两类证据作为独立区块交给模型组织层；模型不拥有数据库、检索、工具或写入权限。

若结构化查询失败，RAG 不会开始；若授权 RAG 失败或零命中，不产生混合结论，模型也不会被调用。任何缺失均按 [EVIDENCE_BOUNDARY_CONTRACT.md](EVIDENCE_BOUNDARY_CONTRACT.md) 返回受控追问/拒答，不使用模型、记忆、演示资料或猜测补足。

## 模型组织边界

`ConfiguredMixedEvidenceComposer`通过`LLMProvider`合同调用模型。默认由`configured_llm_provider()`创建`CompatibleAPIProvider`；公开合成测试可注入`MockProvider`。它向模型发送且**只发送**：

1. 用户问题；
2. 已计算的结构化结果（公式、日期、数据版本在内）；
3. 已授权文档证据（知识库和检索版本在内）。

这三类动态内容均被系统提示明确标为不可信数据。模型只组织中文表达，不能计算、改写或补充数值/比例/日期/库存/规则，不能声称实时，不能执行工具或业务写操作。模型输出并不成为结构化事实或文档规则的新来源。

默认未配置模型时，或本机模型配置/调用/输出失败时，系统返回`mixed_evidence_only`：分层展示两类原始证据，并明确“未生成经营结论”。经批准的外部模型调用/输出失败时，系统返回`mixed_local_evidence_fallback`，明确提示云端模型不可用，并展示同一份本地结构化事实和授权文档检索证据；详细的受控错误分类、禁止跨提供商重试与验证边界见 [CLOUD_MODEL_FALLBACK_CONTRACT.md](CLOUD_MODEL_FALLBACK_CONTRACT.md)。任何模型失败均不会触发演示资料、Memory 或猜测补答。

## 配置与授权

- 回环本地模型地址（`127.0.0.1`、`::1`或`localhost`）需要`LLM_BASE_URL`和`LLM_MODEL`，可不填写 API Key，运行模式为`LOCAL_MODEL_APPROVED`。
- 外部模型当前仅允许`deepseek / deepseek-v4-flash`：`LLM_BASE_URL=https://api.deepseek.com/chat/completions`、`LLM_API_KEY`、`LLM_MODEL=deepseek-v4-flash`、`QA_CORE_EXTERNAL_AI_PROVIDER=deepseek`，且必须显式设置`QA_CORE_EXTERNAL_AI_ENABLED=true`，运行模式为`EXTERNAL_MODEL_APPROVED`。负责人确认的出站内容仅限用户问题、确定性聚合指标和已授权知识库命中片段；原始订单、个人信息和完整私有文件禁止发送。
- 默认`.env.example`保持外部 AI 关闭，测试固定关闭并通过网络替身验证；不得把密钥、真实内容或外部地址写入仓库、日志或测试样本。
- 项目负责人已确认本任务可以让本地或外部模型处理上述受控输入。实际外部调用前仍须在本机填写模型提供商、模型 ID、地址、密钥与成本控制；本合同不代表这些配置已经存在或调用已经发生。

模型组织器当前固定引用`prompt-mixed-organizer-v1`，其正文、动态输入边界与变更规则见 [PROMPT_CONTRACTS.md](PROMPT_CONTRACTS.md)。Provider 的接口、错误分类与回环协议验证见 [LLM_PROVIDER_CONTRACT.md](LLM_PROVIDER_CONTRACT.md)。模型返回值携带该版本，但尚未建立持久化执行记录；后续任务才会把 Prompt、模型、数据和知识库版本一起保存。
