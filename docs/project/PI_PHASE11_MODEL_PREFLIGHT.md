# Pi Agent Phase 11：模型配置预检

> 状态：`first-model-call-completed`
>
> 更新日期：2026-09-08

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

项目负责人已选择外部 Provider：`deepseek`，目标模型为`deepseek-v4-flash`。该模型已存在于项目锁定的 Pi 本地模型目录中；DeepSeek 官方文档的 OpenAI 兼容地址为`https://api.deepseek.com`。

负责人已完成本机密钥写入；受控认证检查返回`authStatus=ready`，Provider 为`deepseek`、模型标识为`deepseek-v4-flash`。检查使用临时 Pi 配置目录和`--no-refresh`，不发送 Prompt 或业务数据，也不输出密钥。Pi 继续处于无内置工具、无会话、离线和显式 Extension 加载边界。

## 本机配置合同

以下变量只允许写入 Git 忽略的本机`.env`：

```dotenv
QA_CORE_EXTERNAL_AI_ENABLED=true
QA_CORE_PI_EXTERNAL_MODEL_ENABLED=true
QA_CORE_PI_MODEL_PROVIDER=deepseek
QA_CORE_PI_MODEL_ID=deepseek-v4-flash
DEEPSEEK_API_KEY=<仅本机填写>
```

Python 只会在两个显式开关均为`true`、Provider/模型完全匹配且密钥非空时，才将`DEEPSEEK_API_KEY`传给单次 Pi sidecar。工具探针、默认`qa_core`运行时和未启用的 Pi 状态探测不会获得该密钥。

已用临时测试密钥完成本机`get_state`验证，得到`deepseek / deepseek-v4-flash`及既有隔离状态；该操作没有发送 Prompt 或访问 DeepSeek 网络，不能替代真实密钥认证或模型调用验证。

## 本机密钥写入

在项目根目录执行以下命令，脚本会以隐藏输入方式读取密钥，并原子写入 Git 忽略的`.env`；文件权限会收紧为`0600`。

```zsh
zsh scripts/configure_pi_deepseek_key.sh
```

脚本只更新 DeepSeek 所需的五项环境变量，不联网、不发送 Prompt，也不显示或记录密钥。配置完成后，下一步才会进行不刷新凭据的认证检查；首次模型调用仍限公开合成问题。

## 进入下一阶段所需条件

认证与首轮公开合成单轮模型调用均已完成（2026-09-08）。是否进入业务问答单轮执行、工具编排或浏览器流程，需由负责人按专项规范另行确认模型 Prompt 范围、业务数据外发与费用边界；不会自动把业务数据或知识库内容发送给外部服务。

## 首次外部调用范围与结果（负责人已确认并执行）

首次调用固定使用`deepseek / deepseek-v4-flash`，仅发送内部固定提示词`Reply with exactly QA_CORE_PI_PUBLIC_SYNTHETIC_OK and nothing else.`及固定系统指令；不发送网页问题、会话历史、商品、订单、经营数据、知识库片段、文件内容、Cookie 或工具结果。

Pi 以单轮、无会话、无工具、无 Extension、无 Skill、无上下文文件和`thinking=off`启动；返回值只确认固定响应与生命周期事件，不保存模型正文。调用目的仅为验证 Provider 连通性与结果转换。

DeepSeek 当前按实际输入/输出 Token 计费。`deepseek-v4-flash`峰时价格为每百万输入 Token `$0.44`、每百万输出 Token `$1.32`，首次请求预期远低于`$0.01`，实际费用以 Provider 账单为准。

2026-09-08 经负责人批准（Provider、公开合成范围、目的与费用边界均已知悉）后，以受控入口`python -m scripts.run_pi_synthetic_model_probe`执行一次真实调用，结果为`success=true`、`provider=deepseek`、`modelId=deepseek-v4-flash`、`responseConfirmed=true`，Pi 事件序列为`agent_start → agent_end → agent_settled`，工具调用 0 次。执行需在 Node 24.19.0（本机`/usr/local/bin/node`，见`pi-runtime/.nvmrc`）位于 PATH 时进行；nvm 默认 v20 会导致 Pi 因缺少 Node 22+ API 启动失败。本项证明 Provider 连通性与回答转换成立，不构成业务问答、工具编排或浏览器流程已启用。
