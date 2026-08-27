# Pi Agent Phase 11：模型配置预检

> 状态：`credential-required`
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

项目负责人已选择外部 Provider：`deepseek`，目标模型为`deepseek-v4-flash`。该模型已存在于项目锁定的 Pi 本地模型目录中；DeepSeek 官方文档的 OpenAI 兼容地址为`https://api.deepseek.com`。

当前`pi auth check --provider deepseek --no-refresh --json`返回`credentials_not_configured`，因此 Pi 预检仍不会得到可用模型标识。Pi 继续处于无内置工具、无会话、离线和显式 Extension 加载边界。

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

负责人需要在本机密钥/环境管理中配置`DEEPSEEK_API_KEY`，不提交 Git、不打印或记录。认证就绪后，下一阶段仅以公开合成问题进行一次受控单轮模型调用，并验证事件、工具失败、超时和回答转换；不会自动把业务数据或知识库内容发送给外部服务。
