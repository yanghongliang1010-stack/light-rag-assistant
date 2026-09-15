# QA Core LLM Provider 合同

> 状态：`verified-loopback-provider`
>
> 范围：模型只负责基于已取得证据组织表达；不参与路由、事实计算、授权判断或业务写入。

## 1. 统一接口

`app.llm_provider.LLMProvider`是模型组织层的唯一依赖，输入为`LLMProviderRequest`，输出为`LLMProviderResponse`：

- 输入只含版本化系统规则、受控用户消息与温度；
- 输出只含文本、运行模式、模型引用与响应明确给出的 Token 数；
- Provider 不接触数据库连接、检索器、工具、会话记忆或写操作。

当前实现包括：

| 实现 | 用途 | 网络行为 |
| --- | --- | --- |
| `CompatibleAPIProvider` | 对接 OpenAI 兼容 Chat Completions API | 仅在`chat()`调用时请求已配置地址 |
| `MockProvider` | 公开合成开发和回归 | 不发起网络请求 |

`configured_llm_provider()`只读取既有模型配置门禁，返回兼容接口 Provider；它本身不建立网络连接。

## 2. 配置与失败语义

Provider 继续复用`get_mixed_model_settings()`：回环本地地址可无 Key；当前批准的外部 Provider 仅为`deepseek / deepseek-v4-flash`，必须使用`https://api.deepseek.com/chat/completions`、`LLM_API_KEY`并显式开启`QA_CORE_EXTERNAL_AI_ENABLED=true`。DeepSeek 固定关闭思考模式、默认输出上限 512 Token；超时默认 30 秒、重试上限最多 1 次，首次受控调用配置为 0 次重试以避免重复计费。

配置缺失统一映射为`MODEL_NOT_CONFIGURED`。传输、响应结构或空响应只映射为`MODEL_RESPONSE_UNAVAILABLE`或`MODEL_RESPONSE_EMPTY`，不向 API、日志或回答暴露上游错误详情。混合分析层再依运行模式映射为`LOCAL_MODEL_UNAVAILABLE`或`EXTERNAL_MODEL_UNAVAILABLE`，并保持已取得的结构化事实和授权文档证据不变。

## 3. 与 Agent Runtime 的边界

```text
POST /api/v1/chat
        |
        v
AgentRuntimeAdapter (qa_core 默认)
        |
        v
规则路由 -> 结构化事实 / 授权 RAG -> MixedEvidenceComposer
                                              |
                                              v
                                        LLMProvider
```

`AgentRuntimeAdapter`负责选择问答运行时；`LLMProvider`仅服务于混合证据的语言组织。两者可以独立替换，不能互相绕过 QA Core 的路由、权限和证据边界。

## 4. 验证记录

- `tests.test_llm_provider`验证兼容接口的固定请求体、超时/重试透传、错误脱敏、Mock 无网络与配置缺失分类。
- `tests.test_mixed_analysis`验证 Provider 输出仍受固定双证据与版本化 Prompt 约束。
- `tests.test_agent_runtime`验证 QA Core/Pi 运行时选择和 Pi 传输失败映射。
- `tests.test_local_protocol_integration.LocalProtocolIntegrationTests.test_rag_and_llm_provider_exchange_json_with_a_loopback_server`启动临时`127.0.0.1`公开合成服务，实际验证 JSON、认证头与模型响应映射；服务在测试结束后关闭。

2026-09-15 经负责人明确确认后，`scripts/run_deepseek_mixed_synthetic_probe.py --confirm-external-call`完成一次受控 DeepSeek 调用。请求只含固定公开合成问题、两条确定性聚合值和公开 SOP 片段；返回`deepseek-v4-flash`、`EXTERNAL_MODEL_APPROVED`和非空响应确认，输入/输出 Token 为410/307。脚本不输出或保存模型正文、密钥、原始订单、个人信息、私有文件或真实业务问题；`LLM_MAX_RETRIES=0`确保本次最多发送一次请求。对应降级、错误脱敏和证据边界由本地公开合成回归覆盖，不能将这一次调用表述为真实业务数据或生产质量验证。

除上述 2026-09-15 单次受控调用外，其余自动验证均未配置外部地址或密钥，且未启动 Pi Gateway、Extension 或业务工具。
