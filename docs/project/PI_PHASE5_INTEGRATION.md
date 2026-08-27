# Pi Agent Phase 5：RPC Transport 集成

> 状态：`verified-offline-rpc-transport`
>
> 完成日期：2026-08-27

## 目标与结果

本阶段建立 QA Core Python 进程到项目专用 Pi 运行时的最小 RPC transport。网关仅允许无会话、无内置工具、无 Extension、无 Skill、无 Prompt Template、无项目上下文发现和离线模式下的`get_state`健康探测。

```text
Python PiRpcGateway
        |
        | one-shot JSONL: get_state
        v
node pi-runtime/scripts/rpc-gateway.mjs
        |
        | Pi --mode rpc --no-session --no-builtin-tools ...
        v
项目固定 Pi 0.84.3
```

`PiRpcGateway`输出的只有四个布尔状态：模型是否已配置、是否禁用内置工具、是否没有会话文件、是否离线。它不向 sidecar 发送用户问题、业务数据、文档、数据库连接、密钥或工具调用。

## 运行时选择

`app.main`会在`QA_CORE_AGENT_RUNTIME=pi`时构造`PiRpcGateway`并交给既有`PiRuntimeAdapter`。当前 Gateway 会先完成受控探测，然后以稳定错误`PI_RUNTIME_CHAT_NOT_CONFIGURED`终止聊天执行；API 层仅返回`PI_RUNTIME_UNAVAILABLE`，不回显 sidecar 原因。

这是刻意的停止点：在下一阶段的 Tool Registry 和最小 Extension 完成前，Pi 不具备 QA Core 的受控事实与授权检索能力，因此不能接收业务问答。默认`qa_core`运行时不启动 Pi，不改变现有问答功能。

## 约束

- Sidecar 每次探测使用临时 Pi 配置目录，退出后删除；不保留 Pi 会话。
- JSONL 入口只接受一条最大 2 KiB 的`get_state`请求；Python 仅接受一条最大 16 KiB 的匹配响应。
- 进程超时固定 10 秒；子进程异常、超时、退出码异常和响应异常统一映射为安全错误。
- `pi-runtime`提供`npm run pi:rpc:gateway:smoke`作为可重复的 sidecar 冒烟命令。

## 验证

- `tests.test_pi_rpc_gateway`覆盖 request 白名单、响应关联、超大/无效响应、未配置聊天和 API 适配器错误脱敏。
- Python `PiRpcGateway().get_state()`已实际调用 Node sidecar，并返回`no_builtin_tools=true`、`no_session=true`与`offline=true`。
- `node --check pi-runtime/scripts/rpc-gateway.mjs`通过。

本阶段没有发送 Prompt、调用模型、加载 Extension 或注册业务工具。下一阶段为 Phase 6 Tool Registry。
