# Pi Agent Phase 7：最小 QA Core Extension

> 状态：`verified-explicit-extension-load`
>
> 完成日期：2026-08-27

## 目标

创建项目级`.pi/extensions/qa-core-tools.ts`，让 Pi 只识别 Phase 6 已定义的四项只读工具合同：

- `query_metric`
- `search_authorized_knowledge`
- `get_product`
- `get_order_snapshot`

Extension 还注册`/qa-core-tools`只读命令，供 RPC 启动过程确认该 Extension 已被加载。

## 安全加载方式

`pi-runtime/scripts/rpc-gateway.mjs`继续带`--no-extensions`，禁止 Pi 自动发现用户或项目中的其他 Extension；同时只通过明确的`--extension <仓库>/.pi/extensions/qa-core-tools.ts`加载该文件。内置工具仍由`--no-builtin-tools`禁用。

```text
Pi --mode rpc
   --no-builtin-tools
   --no-extensions
   --extension .pi/extensions/qa-core-tools.ts
```

sidecar 先执行`get_state`，再执行`get_commands`，只有发现`qa-core-tools`命令才将`extensionLoaded=true`返回给 Python Gateway。这样不依赖路径猜测或启动日志判断加载成功。

## 当前执行边界

工具参数与名称和 Phase 6 的 Pydantic 合同一致；Extension 本身不包含文件、Shell、网络或进程调用。其工具执行器当前返回统一的`TOOL_BACKEND_NOT_ATTACHED`，因为 Pi 到 Python `ToolRegistry`的受控调用桥尚未建立。

因此，本阶段只证明 Extension 的显式加载和工具声明，不让 Pi 获得 QA Core 数据、文档、数据库、密钥或业务写入能力。默认`qa_core`运行时仍不启动 Pi。

## 验证

- `tests.test_pi_extension_contract`验证仅声明四项工具、存在加载确认命令，并且不包含 Bash、读写文件、`fetch`或子进程调用。
- `tests.test_pi_rpc_gateway`验证 Python 只接受带`extensionLoaded`的受控 sidecar 响应。
- `npm run pi:rpc:gateway:smoke`实际启动 Pi，输出`extensionLoaded=true`、`noBuiltinTools=true`、`noSession=true`和`offline=true`。

下一阶段再建立 Pi 到 Python Tool Registry 的受控调用桥；在桥接、工具结果关联和失败恢复验证完成前，不发送业务 Prompt。
