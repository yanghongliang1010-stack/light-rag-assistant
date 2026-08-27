# Pi Agent Phase 11：模型配置预检

> 状态：`configuration-required`
>
> 更新日期：2026-08-27

## 目标

在启用单轮 Pi 问答前，读取当前 Pi 的模型 Provider 与模型标识，并确认既有隔离边界仍然成立。预检只发送 Pi RPC `get_state`，不发送业务问题、工具结果或 Prompt，不触发模型请求。

## 安全输出

Node sidecar 只将下列字段返回 Python：

- `modelConfigured`
- `modelProvider`
- `modelId`
- `noBuiltinTools`
- `noSession`
- `offline`
- `extensionLoaded`

Provider 密钥、认证头、基础地址、完整模型对象、Cookie、文件路径和历史会话均不输出、不记录、不写入 Git。`unknown`不是可用配置，预检会将它视为未配置。

## 本机预检结果

2026-08-27 的本机 Pi 状态返回模型字段为`unknown`，因此当前没有可用于 QA Core 单轮问答的明确 Provider/模型组合。Pi 仍处于无内置工具、无会话、离线和显式 Extension 加载边界。

## 进入下一阶段所需条件

负责人需要在本机 Pi 配置中选择一个 Provider 和精确模型标识，并将认证信息保留在本机密钥/环境管理中。完成后，下一阶段仅以公开合成问题进行一次受控单轮模型调用，并验证事件、工具失败、超时和回答转换；不会自动把业务数据或知识库内容发送给外部服务。
