# Pi Agent Phase 3 / Phase 4 映射

> 状态：`verified-provider-runtime-boundary`
>
> 完成日期：2026-08-27

## 结论

QA Core 已将模型能力收敛到独立`LLMProvider`合同，并复核现有`AgentRuntimeAdapter`作为运行时入口。默认运行时仍是`qa_core`，模型仍仅在混合证据已齐备时按配置调用；两者均不改变路由、数据访问与写操作控制权。

```text
FastAPI chat
    |
    v
AgentRuntimeAdapter
    |- qa_core -> 既有受控业务编排
    `- pi      -> PiRuntimeGateway 合同（尚未启用传输）
                    |
                    v
              MixedEvidenceComposer
                    |
                    v
              LLMProvider
              |- CompatibleAPIProvider
              `- MockProvider
```

## Phase 3：LLM Provider

| 专项要求 | QA Core 实现 | 结论 |
| --- | --- | --- |
| 业务代码不直连特定模型 SDK | `app/llm_provider.py` | 统一`LLMProvider`合同 |
| 兼容模型 Provider | `CompatibleAPIProvider` | 复用既有 OpenAI 兼容协议与超时/有限重试 |
| 开发/回归 Mock | `MockProvider` | 无网络公开合成测试 |
| 配置门禁 | `configured_llm_provider()`与`get_mixed_model_settings()` | 外部模型必须显式开关与 Key |
| 稳定失败 | `LLMProviderUnavailable` | 不回传提供商细节；上层按本地/外部模式受控降级 |

## Phase 4：Agent Runtime Adapter

`app/agent_runtime.py`保持稳定输入`AgentRuntimeRequest`与输出`AgentRuntimeExecution`：

- `FallbackRuntimeAdapter`继续调用既有 QA Core 编排，作为默认运行时；
- `PiRuntimeAdapter`只依赖传输无关的`PiRuntimeGateway`协议，异常统一为`PI_RUNTIME_UNAVAILABLE`；
- `QA_CORE_AGENT_RUNTIME=pi`但未注入网关时，启动明确拒绝`PI_RUNTIME_GATEWAY_NOT_CONFIGURED`；
- Pi 失败不隐式重跑 QA Core，防止未来工具动作重复执行。

## 验证

公开合成配置下，`tests.test_llm_provider`、`tests.test_mixed_analysis`与`tests.test_agent_runtime`共 17 项通过；Ruff 格式与静态检查通过。另以临时回环 HTTP 服务实际验证`CompatibleAPIProvider`的请求和响应映射；不连接第三方服务。

## 本阶段停止位置

下一阶段才实现 Pi RPC Gateway、Pi 进程监督和最小 Extension。Tool Registry、数据库业务工具、任意 SQL、写操作和真实 Provider 配置不属于本阶段。
