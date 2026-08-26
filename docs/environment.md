# Pi 运行环境锁定记录

- 安装日期：2026-08-27
- Pi 包：`@earendil-works/pi-coding-agent@0.84.3`
- Node.js：`24.19.0`，`darwin-x64`
- npm：`11.17.0`
- 安装位置：仓库内`pi-runtime`
- 版本文件：`pi-runtime/.nvmrc`
- 依赖锁：`pi-runtime/package-lock.json`

## 锁定原因

Phase 0 已在当前 Intel Mac 与 macOS 12.7.6 上验证该组合能够运行 Pi CLI，并能以离线、无会话、无内置工具模式完成 RPC `get_state`请求和正常退出。精确版本与锁文件用于保持开发、测试和后续 Linux 部署的依赖可复现性。

## 安装边界

- 不进行 npm 全局安装，不改变系统 Node、Python 或 QA Core 的 Python 虚拟环境。
- npm 生命周期脚本保持禁用，非当前平台可选依赖不安装。
- `node_modules`、Pi 本地状态、会话、密钥和 npm 调试日志不进入 Git。
- Phase 0 不加载 Extension、不调用 Provider 或模型，也不接触业务数据。

## 升级风险

Pi 或 Node 升级可能改变 RPC 消息、启动参数、工具权限和退出行为。升级必须建立独立分支，重新执行版本检查、`pi-runtime/scripts/rpc-smoke.mjs`、`scripts/preflight.sh`和后续集成回归；验证完成前不得替换当前锁定组合。
