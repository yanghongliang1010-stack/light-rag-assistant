# Pi Agent Phase 8：受控只读 Tool Bridge

> 状态：`verified-local-unix-socket-bridge`
>
> 完成日期：2026-08-27

## 目标

把 Pi Extension 已声明的四项工具连接到 Phase 6 的`ToolRegistry`，同时保持工具调用只能在当前 QA Core 进程与其启动的 Pi sidecar 之间发生。

## 调用路径

```text
Pi Extension
  -> Node qa-core-tool-bridge.mjs
  -> 本机 Unix Socket（单次连接 / 单条 JSONL）
  -> PiToolBridgeServer
  -> ToolRegistry
  -> 四项只读业务工具
```

桥接不使用 HTTP 端口，不接受角色、数据库连接、应用对象、文件路径或自由执行指令。服务端固定为`owner`与`read_only=true`，并继续由`ToolRegistry`执行工具名白名单、Pydantic 参数校验、稳定错误码和安全日志。

## 生命周期与权限

- 仅在`QA_CORE_AGENT_RUNTIME=pi`且创建 Gateway 后延迟启动。
- Socket 位于`/private/tmp`下本次进程独有的目录；目录权限为`0700`，Socket 权限为`0600`。
- Python 只把 Socket 路径传给本次 sidecar；sidecar 只把该变量传给明确加载的 QA Core Extension。
- 网关或 FastAPI 进程关闭时，会停止桥接并删除临时目录。
- 每个连接只允许一个最大 16 KiB 的 JSONL 请求，协议字段固定为`id`、`type`、`tool_name`与`arguments`；结果只返回`ToolResult`的受控字段。

## 不包含的能力

- 不开放网络监听、外部 API、Shell、文件读写、进程启动或业务写操作。
- 不向 Pi 发送聊天问题或模型输入；`PiRpcGateway.run`仍拒绝尚未实现的 Pi 聊天执行。
- 不改变默认`qa_core`运行时和现有浏览器问答链路。

## 验证

- `tests.test_pi_tool_bridge`实际创建私有 Unix Socket，验证目录权限、固定协议、服务端权限上下文和受控商品字段。
- 同一测试实际运行 Node 客户端，通过 Unix Socket 调用`get_product`，确认 Python Registry 结果能够返回 Node 侧。
- `tests.test_pi_rpc_gateway`验证仅在注入 Registry 时传递 Socket 路径，并在`close()`后删除它。
- `npm run pi:rpc:gateway:smoke`仍实际启动 Pi，确认明确 Extension 在无内置工具、无会话与离线边界下加载成功。

这证明的是本机受控桥接与公开合成自动回归；尚未验证 Pi 聊天回合、模型决策、浏览器流程或真实业务数据运行。
