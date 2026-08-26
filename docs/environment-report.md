# Pi Agent 融合环境报告

- 检查日期：2026-08-27
- 执行阶段：Phase 0（环境检查、项目专用安装与最小验证）
- 项目分支：`codex/pi-agent-runtime-fusion`
- 检查脚本：`scripts/preflight.sh`
- 结果：**通过，14 项通过、0 项风险、0 项失败**

本报告只记录版本、兼容性和资源汇总，不记录设备序列号、硬件 UUID、账号、密钥、连接串或私有数据路径。本阶段只在仓库的`pi-runtime`目录安装项目依赖，没有全局安装、常驻服务、模型调用或系统配置变更。

## 1. 设备信息

| 项目 | 检查结果 | 状态 |
| --- | --- | --- |
| 机型 | MacBookPro12,1 | 已确认 |
| CPU | Intel Core i5，2 核，`x86_64` | 已确认 |
| 内存 | 8 GB | 已确认 |
| 系统 | macOS 12.7.6（21H1320） | 已确认 |
| 项目磁盘剩余 | 34.0 GiB，已使用 65% | 通过，仍需控制本机构建与模型体积 |

## 2. 当前环境

| 组件 | 当前版本/位置 | 判断 |
| --- | --- | --- |
| Python | 3.12.0 | 与项目 `.python-version`、Ruff `py312` 基线一致 |
| pip | 23.2.1 | 可用；本项目继续只在 `.venv` 中安装 Python 依赖 |
| 项目虚拟环境 | `.venv` / Python 3.12.0 | 可用 |
| Node.js | 24.19.0，darwin-x64 | 满足当前 Pi 包的 Node `>=22.19.0` 要求 |
| npm | 11.17.0 | 可用 |
| Git | 2.37.1 | 可用，当前目录已经是 Git 仓库 |
| Homebrew | 6.0.19 | 可用；本阶段未执行安装 |
| PostgreSQL 客户端 | 16.14 | 可用，延续 QA Core PostgreSQL 16 基线 |
| Redis Server | 7.4.2 | 现有 QA Core 私有运行时可用；未加入全局 PATH |
| Pi CLI | 0.84.3，项目专用`pi-runtime` | 版本与离线 RPC 验证通过 |

## 3. 官方 Pi 版本核对

2026-08-26 通过 npm 官方注册表只读查询确认：

- 包名：`@earendil-works/pi-coding-agent`
- 当前版本：`0.84.3`
- Node 引擎：`>=22.19.0`
- npm 包 SHA-1：`c040a5c2cfacd996731ce302a323269f124c8bdc`
- 安装脚本策略：遵循官方文档使用 `--ignore-scripts`
- 官方文档：<https://pi.dev/docs/latest>
- 官方包：<https://www.npmjs.com/package/@earendil-works/pi-coding-agent>

当前 Node 24.19.0 满足声明的引擎要求。Pi 0.84.3 已在这台 Intel Mac 上完成`pi --version`、离线 RPC 最小进程和正常退出验证；Extension 加载、Provider 与业务工具不属于 Phase 0，仍需后续独立验证。

## 4. 兼容组件

- QA Core 的 Python 3.12.0 虚拟环境已经存在，现有工程无需为了 Pi 改回 Python 3.11。
- Node 24.19.0 的版本和 `darwin-x64` 架构满足 Pi 0.84.3 的声明要求。
- Git、Homebrew、PostgreSQL 16 客户端和 Redis 7.4.2 均已存在。
- 现有 `AgentRuntimeAdapter` 已隔离 Python 业务层与未来 Node/Pi 进程，Pi 安装失败不会使 QA Core 现有问答链路失效。
- 当前仓库已有 FastAPI、`health/live`、`health/ready`、测试和运行说明，后续不重复创建第二套项目骨架。

## 5. Pi 安装与最小验证

- 安装位置：`pi-runtime/node_modules`，未执行全局安装。
- 锁定方式：`package.json`精确版本与`package-lock.json`。
- 安装策略：npm 生命周期脚本禁用，非当前平台可选依赖省略。
- 供应链检查：npm 审计 0 个漏洞。
- 版本检查：`npm run pi:version`返回`0.84.3`。
- RPC 检查：离线模式启动，禁用会话、内置工具、Extension、Skill、Prompt Template、项目上下文发现与审批，只发送`get_state`；响应关联与进程退出均成功。
- 临时状态：使用临时 Pi 配置目录，检查结束后删除；没有创建持久会话或调用模型。

## 6. 风险组件

| 风险 | 当前判断 | 控制方式 |
| --- | --- | --- |
| 老 Intel Mac 与 macOS 12 | Pi CLI、RPC 与退出已验证；Extension 和 Provider 尚未验证 | 后续按阶段分别验证，不把最小 RPC 结果外推为完整集成 |
| 8 GB 内存 | 足够运行小型 API、Redis 和单 Worker，不适合同时启动大型本地模型与重型容器 | 单进程/单 Worker，限制并发，不在 Phase 0 下载模型 |
| 34.0 GiB 剩余磁盘 | 当前足够，但 Node 包、Docker 镜像和模型容易快速占用空间 | 后续阶段继续保留 10 GiB 安全线 |
| Node 24 与 Pi 版本升级 | 当前组合已验证，未来升级仍可能改变 RPC 行为 | 通过`.nvmrc`和锁文件固定，升级时重跑本报告中的检查 |
| Redis 不在全局 PATH | 直接运行`redis-server`会显示未找到 | Preflight 通过`QA_CORE_PRIVATE_ROOT`检查现有私有运行时 |
| Pi 内置工具权限过大 | 默认文件、编辑和 Bash 工具不符合业务问答权限边界 | 后续使用`--no-builtin-tools`并仅注册 QA Core 白名单只读工具 |

## 7. 推荐版本矩阵

| 组件 | 本机开发/Pilot | Linux 部署 | 说明 |
| --- | --- | --- | --- |
| Python | 3.12.0 | 3.12.0 | 与现有 QA Core 锁定版本一致 |
| FastAPI | 继续使用`requirements.lock`版本 | 同一锁文件 | 不在 Phase 0 升级 |
| Node.js | 24.19.0 | 22.19+ LTS 或经验证的 24.x | Pi 0.84.3 要求`>=22.19.0` |
| npm | 11.17.0 | 与 Node 配套 | 后续只使用项目锁文件 |
| Pi | 0.84.3，已验证 | 同一精确版本 | 通过项目锁文件安装，不使用全局版本 |
| PostgreSQL | 16.14 客户端/现有 PostgreSQL 16 合同 | PostgreSQL 16 | 不更换现有数据层 |
| Redis | 7.4.2 私有运行时 | Redis 7.4.x | 仅承担既有队列/缓存边界 |

## 8. 本机方案

```text
浏览器
  ↓
现有 FastAPI / QA Core（Python 3.12）
  ↓ AgentRuntimeAdapter
FallbackRuntimeAdapter（始终可用）
  └─ PiRuntimeAdapter（Phase 0 已通过，后续阶段再接入）
       ↓ 本机回环、受监督 JSONL/RPC
     Pi Node sidecar（精确版本、关闭内置工具）
```

- Python 与 Node 使用独立依赖和锁文件。
- Pi 进程失败不得影响现有 QA Core 结构化查询和授权 RAG。
- 不把数据库连接、私有路径、原始订单行或授权文档全文交给 Pi。
- 本机只监听回环地址，不在本阶段新增公网端口。

## 9. Linux 方案

- 使用 x86_64 Linux 主机，Python 3.12.0 与 Node 22.19+ LTS。
- Pi、QA Core API、Worker、Redis 和 PostgreSQL 分别受监督运行。
- Pi sidecar 继续关闭内置工具，只暴露白名单业务工具。
- 配置、凭据、数据库和日志进入部署环境的密钥/持久化目录，不写入镜像或 Git。
- 只有本机 RPC 和合成回归通过后，才准备 Docker、Nginx、HTTPS 与 CI/CD。

## 10. 本阶段未安装或启用

- Docker、Docker Compose、Nginx
- PGVector、BM25/Rerank 新依赖
- 新的 PostgreSQL、Redis 或消息队列服务
- 本地大模型、Embedding 模型和任何付费云模型
- Multi-Agent、Text-to-SQL、Kafka、Kubernetes

## 11. Phase 1 执行方案

Phase 0 通过后，下一轮只完成项目规范中的 Phase 1/Phase 2 基线映射：

1. 核对现有目录是否覆盖 API、runtime、tools、tests、docs 与未来 Pi sidecar 边界，不重复搭建第二个 FastAPI 项目。
2. 复用现有 FastAPI 应用、统一错误模型、Request ID、`health/live`和`health/ready`。
3. 将 Pi 依赖状态作为独立 readiness 证据，不把 Pi 不可用伪装成 QA Core 整体不可用。
4. 使用现有公开合成测试验证默认`qa_core`运行时不回归。
5. 输出 Phase 1/2 映射报告并停止；LLM Provider、Pi RPC 和 Extension 留到后续规定轮次。

## 12. 下一步建议

1. 按`PI_AGENT_PROJECT.md`进入 Phase 1/Phase 2 基线映射，不直接开发 Extension 或业务工具。
2. 复核现有 FastAPI、`AgentRuntimeAdapter`、健康检查和配置边界的复用关系。
3. 保持默认`qa_core`运行时不变，先输出映射与冲突清单。
4. 下一阶段完成并验证后再建立独立 Git 检查点。
