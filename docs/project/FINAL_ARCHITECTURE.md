# QA Core 最终架构总览

QA Core 采用单负责人、本机 Web + API + Worker 的零售运营问答架构。系统围绕“数据导入—版本发布—受控查询—来源展示—运行观测—备份恢复”形成闭环。

```text
浏览器（127.0.0.1:8011）
        │ 登录 / 导入 / 问答 / 商品目录 / 状态看板
        ▼
FastAPI Web 与 API
   ├── 认证与会话（PostgreSQL）
   ├── Agent Runtime Adapter（QA Core / Pi RPC 隔离层）
   ├── 13 Agent / 9 工作流 / 26 Skill / 11 个只读 Tool 的控制面
   ├── 结构化指标服务（已发布数据版本）
   ├── 商品目录查询（只读）
   ├── 短期对话上下文与短时响应缓存（仅独立只读问答）
   └── 受控执行记录、日志与指标
        │
        ├── PostgreSQL：账号、导入任务、数据版本、业务事实、执行记录
        └── Redis → Celery Worker：导入校验、9 个 Checkpoint、发布
                              │
                              └── 私有数据区：导入文件、隔离文件、导出、备份、恢复记录
```

## 组件职责

| 组件 | 职责 |
| --- | --- |
| Web / API | 登录、问答、文件上传、任务状态、商品目录、来源与运行指标展示。 |
| Agent Runtime Adapter | 统一 QA Core 与后续 Pi RPC 运行时输入输出，防止 Agent SDK、会话和事件类型污染业务层。 |
| 多 Agent 控制面 | 版本化 Agent/Skill/Workflow、固定 DAG、受控 Supervisor、Tool Gateway、G1-G7 发布门禁与安全轨迹。 |
| 响应缓存 | 在单个 Web 进程内按用户、运行时、数据/知识版本隔离的 TTL/LRU/single-flight 缓存；不作为事实来源、不跨进程。 |
| PostgreSQL | 账号、会话、导入任务、候选与发布数据版本、结构化事实和受控执行凭证。 |
| Redis / Worker | 处理长耗时导入任务，按 Checkpoint 完成校验、候选版本构建与原子发布。 |
| 结构化指标服务 | 根据固定指标合同对已发布数据计算销售额、销量、记录利润和记录利润率等指标。 |
| RAG 与 Prompt 合同 | 承载已授权规则、FAQ 与 SOP 的检索和表达；Prompt 只组织已验证证据。 |
| 运行与恢复工具 | 受控日志、最小指标、macOS 通知、加密备份、隔离恢复、发布与回滚记录。 |

## 固定运行单元

| 单元 | LaunchAgent 标签 |
| --- | --- |
| Web | `com.nes-ai.qa-core-pilot-web` |
| Redis | `com.nes-ai.qa-core-pilot-redis` |
| Worker | `com.nes-ai.qa-core-pilot-worker` |

完整字段、版本、导入和安全规则分别见数据字典、兼容规则与日常运行 SOP。
Pi 融合边界、当前问题和分阶段接入顺序见[PI_AGENT_FUSION_ASSESSMENT.md](PI_AGENT_FUSION_ASSESSMENT.md)。
