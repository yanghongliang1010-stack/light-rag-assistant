# Pi Agent Phase 10：实际只读工具探针

> 状态：`verified-pi-extension-to-registry`
>
> 完成日期：2026-08-27

## 目标

在不发送业务问题、不调用模型的前提下，实际验证 Pi 扩展能调用 QA Core 的受控工具桥，并将结果安全返回 Python。

## 固定探针

Extension 新增仅用于公开合成回归的`/qa-core-tool-probe`命令：

```text
Pi RPC prompt /qa-core-tool-probe
  -> QA Core Extension
  -> callToolBridge(get_product, { product_id: P1001 })
  -> Unix Socket Tool Bridge
  -> ToolRegistry
  -> Pi custom message
  -> Node sidecar 只提取受控 ToolResult
  -> Python PiRpcGateway.probe_tool_bridge()
```

商品编号固定为公开合成的`P1001`，调用方不能传入自由工具名、参数、Prompt、文件路径或模型设置。探针不触发 LLM turn，`pi.sendMessage(..., { triggerTurn: false })`只用于回传探针的受控结果。

## 验证

- `tests.test_pi_tool_probe`实际运行 Node/Pi 进程、明确加载 QA Core Extension、创建私有 Unix Socket，并验证`get_product`结果返回 Python。
- 回归确认结果不包含商品描述，且没有注入数据库连接、文件、Shell、网络或写操作。
- `npm run pi:rpc:gateway:smoke`继续确认普通离线 RPC 状态探测处于无内置工具、无会话边界。

该结果证明 Pi Extension 到只读 Registry 的实际调用通路；并不等于 Pi 聊天、模型回答、浏览器问答或真实业务数据运行已启用。
