# QA Core 与 Pi Agent 融合评估

> **当前实现核对（2026-09-15）：** 本文保留融合前的评估与方案选择。Pi RPC transport、显式 Extension、Unix Socket 只读 Tool Bridge、受控业务单轮、Supervisor/固定 DAG、Guard 和 Tool Gateway 均已有后续实现；当前产品状态与边界以 [企业级执行基线](ENTERPRISE_MULTI_AGENT_EXECUTION_BASELINE.md)、[最终文档与数据验收](FINAL_DOCUMENTATION_AND_DATA_ACCEPTANCE.md) 和 `STATUS.md` 为准。

本项目内完整实施规范为根目录[`PI_AGENT_PROJECT.md`](../../PI_AGENT_PROJECT.md)。后续 Pi Agent 相关开发不再依赖下载目录中的外部路径。

## 1. 本次结论

融合可行，但不应把 QA Core 改造成另一套重复的“全家桶”。QA Core 已经具备业务路由、结构化指标、授权 RAG、模型组织、Memory、异步导入、Checkpoint、认证、日志、指标和恢复链路。Pi 最适合放在最外层的 Agent Runtime，负责会话、事件和受控工具调度；业务事实、权限、证据和写操作边界继续由 QA Core 掌握。

本分支已建立第一层可运行接口：

```text
FastAPI /api/v1/chat
        │
        ▼
AgentRuntimeAdapter
   ├── FallbackRuntimeAdapter → 现有 QA Core 编排（当前启用）
   └── PiRuntimeAdapter       → Pi RPC Gateway（接口已固定，传输待接入）
        │
        ▼
统一 AssistantResult
路由 / 来源 / 数据版本 / 知识版本 / 降级原因
```

`QA_CORE_AGENT_RUNTIME=qa_core`为安全默认值。配置为`pi`但没有注入网关时，应用会以`PI_RUNTIME_GATEWAY_NOT_CONFIGURED`拒绝启动，不会静默绕过现有安全链路。

## 2. 为什么采用 RPC/Sidecar，而不是 Python 直接引用 SDK

当前 Pi SDK 是 Node.js/TypeScript 包，QA Core 是 Python/FastAPI。Pi 官方同时提供基于 stdin/stdout JSONL 的 RPC 模式，适合跨语言和进程隔离。因此后续建议采用独立、受监督的 Pi RPC 进程或 Node sidecar，而不是让 Python 业务模块依赖 TypeScript 类型，也不依赖 Pi TUI。

建议运行边界：

```text
QA Core Python API
    │ 受控 AgentRuntimeRequest / AgentRuntimeResult
    ▼
Pi RPC Gateway（独立进程）
    │ JSONL，固定超时、消息大小、关联 ID
    ▼
Pi --mode rpc --no-session --no-builtin-tools
    │
    └── 只注册 QA Core 只读工具，不开放 bash/read/write/edit
```

## 3. 能直接复用的能力

| Pi 方案能力 | QA Core 当前对应能力 | 融合决策 |
| --- | --- | --- |
| Agent Runtime Adapter | 本分支新增`app/agent_runtime.py` | 立即采用 |
| 规则优先 Router | `app/routing.py` | 原样保留，不能交给模型改写 |
| Knowledge / Database / Mixed 路由 | 授权 RAG、受控指标、混合分析 | 原样复用 |
| Tool Registry | `app/tool_registry.py`与业务服务 | 已建立四项只读 Tool Contract，并只通过本机 Unix Socket 提供给明确加载的 Pi Extension |
| Memory | `app/memory.py` | 继续只保存短期引用和偏好 |
| Checkpoint / Queue | 导入任务、Redis、Celery、Checkpoint | 继续只服务长任务 |
| 日志、指标、降级 | 关联 ID、AI/API/导入指标、失败矩阵 | 扩展 Pi 运行时事件，不复制系统 |
| 模型 Provider 抽象 | 当前兼容模型组织器与外部调用门禁 | 保留；模型不能成为业务事实来源 |

## 4. 当前不能直接合并的部分

### 4.1 Pi 文件是方案文档，不是源码

项目根目录现已纳入完整`PI_AGENT_PROJECT.md`。该文件是架构与实施规范，不包含可编译项目、依赖锁、工具实现或自动测试，因此不能按传统源码合并；本分支会按文档阶段逐项实现并保留验证记录。

### 4.2 Pi SDK 与 QA Core 技术栈不同

Pi SDK 运行在 Node.js/TypeScript，QA Core 运行在 Python。直接在 Python 进程内“安装 SDK”不可行；应使用官方 RPC 模式或维护一个小型 Node sidecar。

### 4.3 默认工具权限过大

Pi 是通用编码 Agent，其内置文件、Shell、编辑工具不适合直接暴露给零售问答用户。Pi 官方同时说明它本身不提供文件系统、进程、网络或凭据权限沙箱，而是继承启动用户和进程的权限。正式接入必须使用`--no-builtin-tools`，只注册 QA Core 白名单只读工具，并把 Pi sidecar 放入独立操作系统权限或容器边界。高风险动作仍由现有路由拒绝或转人工，不能让 Extension 放宽权限。

### 4.4 Text-to-SQL 与当前安全合同冲突

原方案包含 Text-to-SQL，但 QA Core 明确禁止模型生成任意 SQL。结构化查询应继续使用`MetricQueryPlan`、固定字段、固定公式和已发布版本；Pi 只能选择受控工具，不能提交 SQL 文本。

### 4.5 不能自动逐请求回退

一次 Pi 调用可能已经触发工具或产生事件。若超时后自动再执行 QA Core，未来加入写工具时会造成重复动作。本阶段只在启动时显式选择运行时；Pi 故障返回稳定错误，不做隐式双执行。

## 5. 下一阶段改进顺序

1. 固定 Pi 包版本、Node 版本、RPC 协议样例和安装来源，并加入独立依赖锁与供应链审计。
2. 实现受监督的`PiRpcGateway`：严格 JSONL 分帧、请求 ID、最大消息、30 秒超时、子进程退出检测和安全关闭。
3. 为 Pi 创建最小 Extension，只注册已有的四项只读工具，默认关闭全部内置工具；不得向模型发送数据库连接、原始订单行、私有路径或授权文档全文。
4. 将 Pi 事件映射到现有`X-Correlation-ID`、AI 运行指标和结构化日志，只记录固定类别、耗时、Token 和工具名。
5. 使用公开合成数据完成 Gate 2 回归，再做隔离进程协议测试；最后由负责人决定是否在 Pilot 启用。

## 6. 暂不扩展的能力

- Multi-Agent、Supervisor 和动态子 Agent；当前单 Agent 路由已足够。
- 任意 SQL、数据库写操作、退款/取消/改价/调库存工具。
- Kafka、Kubernetes、Milvus 或新的数据库体系。
- 在没有评测结果前引入新的向量库、Reranker 或长期 Memory。
- 将 Pi 会话文件当作业务审计、数据版本或任务事实来源。

## 7. 本分支验收标准

- 默认运行时下现有聊天接口与回答字段保持兼容。
- API 返回实际运行时名称与运行时合同版本。
- Pi 适配器可通过注入网关进行合成测试，且传输异常只返回固定错误码。
- 配置`pi`但网关不存在时拒绝启动，不伪装为已经接入 Pi。
- 不新增 Node/Pi 依赖，不调用外部模型，不读取或修改私有业务数据。

## 8. 参考资料

- Pi SDK：<https://pi.dev/docs/latest/sdk>
- Pi RPC Mode：<https://pi.dev/docs/latest/rpc>
- Pi 官方仓库与权限说明：<https://github.com/earendil-works/pi>
