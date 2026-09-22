# QA Core Pi Runtime

该目录只管理 QA Core 融合分支所需的 Pi Node 运行依赖，不存放模型密钥、Pi 会话、用户设置或业务数据。

## 安装边界

- Node 版本：见`.nvmrc`，并满足`package.json`中的最低版本。
- Pi 使用精确版本，不使用浮动版本范围。
- npm 生命周期脚本通过`.npmrc`和安装命令双重禁用。
- `node_modules/`、`.pi/`和 npm 调试日志由仓库根目录`.gitignore`排除。
- 不执行全局安装，不改变系统 Node、npm 或 Python 环境。

## Phase 0 验证

```bash
cd pi-runtime
npm run pi:version
npm run pi:rpc:smoke
npm run pi:rpc:gateway:smoke
```

RPC 冒烟检查使用临时 Pi 配置目录和离线模式，禁用会话、内置工具、Extension、Skill、Prompt Template 与项目上下文发现，只发送不调用模型的`get_state`命令。检查结束后会删除临时目录。

`pi:rpc:gateway:smoke`通过 QA Core 的项目级 RPC sidecar 发送受控`get_state`和`get_commands`指令，用于验证 Node sidecar、Pi transport 与唯一显式指定的 QA Core Extension；它不会发送用户问题或业务数据。
