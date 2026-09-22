# NES-AI QA Core

[![CI](https://github.com/yanghongliang1010-stack/nes-ai-qa-core/actions/workflows/ci.yml/badge.svg)](https://github.com/yanghongliang1010-stack/nes-ai-qa-core/actions/workflows/ci.yml)

Pi Agent 融合分支的完整专项实施规范见 [`PI_AGENT_PROJECT.md`](PI_AGENT_PROJECT.md)，融合现状、冲突项与改进顺序见 [`docs/project/PI_AGENT_FUSION_ASSESSMENT.md`](docs/project/PI_AGENT_FUSION_ASSESSMENT.md)。当前运行、文档和公开数据的最终核对见 [`docs/project/FINAL_DOCUMENTATION_AND_DATA_ACCEPTANCE.md`](docs/project/FINAL_DOCUMENTATION_AND_DATA_ACCEPTANCE.md)。

用 FastAPI 提供接口，将问题路由到知识库、商品、订单、文档或人工确认流程，并以 `session_id` 隔离会话状态。

> **来源说明：** 本仓库是根据 NES-AI 前置问答阶段的能力边界重新整理的独立开源演示版。

无需 Docker，无需本地大模型；没有 API Key 也能完成全部本地演示。配置阿里云百炼后，可选用 `text-embedding-v4` 做语义向量检索，再由 `qwen3-rerank` 重排候选片段。

## 已实现能力

| 场景 | 实现方式 | 数据边界 |
| --- | --- | --- |
| 知识问答 | TXT 切分、来源返回；本地 TF-IDF 或百炼 Embedding + Rerank | 无 Key/云端异常自动降级；生成回答仍是独立可选项 |
| 商品查询 | 规则路由 + 本地只读商品工具 | `data/products.json` 模拟数据 |
| 订单查询 | 订单号识别 + 本地只读订单工具 | `data/orders.json` 模拟数据，不按姓名或手机号查询 |
| 文档管理 | 上传、列表、关键词搜索 | UTF-8 TXT，本地文件与 JSON 索引 |
| 人工确认 | 退款、退货、取消、改地址等高风险动作拦截 | 只提示人工核验，绝不修改订单或资金状态 |
| 会话状态 | `session_id`隔离的实体、任务与有限偏好；Pilot 可将白名单上下文持久化到 PostgreSQL | 不保存完整问题、答案、Prompt、思维链或业务明细；支持 TTL 与主动清除 |
| 指代消解 | 将“这个订单”“它的库存”等补全为最近实体编号 | 简单规则，不是通用语义指代模型 |
| 本地多 Agent | Supervisor / 固定 DAG 编排 13 个版本化 Agent、9 条工作流、26 项运行时 Skill 与 11 个只读 Tool | 不允许 Agent 自由生成工具或越权写入；当前业务工具使用公开合成 Mock 数据 |
| 短时响应缓存 | 独立只读问答的进程内 HMAC 隔离、TTL/LRU 与同键 single-flight 合并 | 默认 45 秒、512 项；按用户、运行时和数据/知识版本隔离；上下文追问、拒答、错误和降级不缓存 |
| Agent Studio | 登录后查看 Agent、职责 Skill、工作流版本、运行轨迹和合成评测基线 | 负责人已完成本机浏览器 Gate 4；不等同真实业务系统、生产流量或 SaaS 验收 |

## 明确未实现

本仓库没有实现 Milvus、Java/Spring Boot、RocketMQ、LoRA 微调、真实支付/订单写入、完整 RBAC、多租户、生产级监控或生产 SLA。当前多 Agent 是本机固定图与最小权限实现，不是可任意扩展工具、跨租户调度或云端托管的 SaaS 平台。

## 请求流程

### 模块架构

```mermaid
flowchart TB
    C[Swagger / API Client] --> A[FastAPI /api/v1]
    A --> S[EcommerceAssistant 编排层]
    S --> I[五类意图路由]
    S --> M[session_id 会话事实]
    S --> T[商品 / 订单 / 文档只读工具]
    S --> R[RAG 检索接口]
    R --> L[本地 TF-IDF 兜底]
    R --> B[百炼 text-embedding-v4]
    B --> K[本地哈希向量缓存]
    B --> Q[百炼 qwen3-rerank]
    S --> G[可选生成模型]
    S --> O[答案 + 来源 + 实际检索模式]
```

### 单次请求流程

```mermaid
flowchart LR
    U[用户问题 + session_id] --> M[会话事实与简单指代消解]
    M --> R{可解释意图路由}
    R -->|knowledge_qa| K{百炼检索已配置?}
    R -->|product_query| P[只读商品工具]
    R -->|order_query| O[只读订单工具]
    R -->|document_management| D[文档列表/搜索/上传说明]
    R -->|human_confirmation| H[高风险动作拦截]
    K -->|否| T[本地 TF-IDF]
    K -->|是| V[text-embedding-v4 语义召回]
    V --> Q[qwen3-rerank 候选重排]
    V -.重排失败.-> C[保留 Embedding 排序]
    V -.向量调用失败.-> T
    T --> F{已配置生成模型?}
    Q --> F
    C --> F
    F -->|否| E[检索原文 + 来源]
    F -->|是| L[兼容 Chat Completions 的云端生成]
    P --> A[结构化回答]
    O --> A
    D --> A
    H --> A
    E --> A
    L --> A
```

详细演进边界见 [`docs/ARCHITECTURE_EVOLUTION.md`](docs/ARCHITECTURE_EVOLUTION.md)。

## 3 分钟公开演示

正式 QA Core 工程基线固定使用 CPython 3.12.0（见 [`.python-version`](.python-version) 与[依赖策略](docs/project/DEPENDENCY_POLICY.md)）。下面仅启动公开合成演示，不会读取真实数据、启动数据库/Redis/Worker或启用外部 AI。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
zsh backend/scripts/start_local_demo.sh
```

浏览器打开：

```text
http://127.0.0.1:8010/docs
```

健康检查：

```bash
curl http://127.0.0.1:8010/api/v1/health/live
```

停止演示：`zsh backend/scripts/stop_local_demo.sh`。详细的前提、日志位置、失败处理和安全边界见[本地演示运行手册](docs/project/LOCAL_DEMO_RUNBOOK.md)。`live=ok`只代表 Python 进程响应，不能代替登录、真实数据导入或正式依赖就绪。

## 最短演示路径

先在 Swagger 使用 `POST /api/v1/documents` 上传 `backend/data/ecommerce_faq.txt`，再依次调用 `POST /api/v1/chat`。

### 1. 商品查询与追问

```json
{"session_id":"interview-demo","question":"轻羽降噪耳机多少钱？"}
```

```json
{"session_id":"interview-demo","question":"它的库存还有多少？"}
```

第二次回答的 `resolved_question` 会补入 `P1001`，说明同一会话读到了商品关键事实。

### 2. 订单查询与风险拦截

```json
{"session_id":"interview-demo","question":"订单 ORD-10001 的物流到哪里了？"}
```

```json
{"session_id":"interview-demo","question":"这个订单可以退款吗？"}
```

退款请求会返回 `intent: human_confirmation`、`needs_human_confirmation: true`，且代码没有订单写接口。

### 3. 无 Key 知识问答

```json
{"session_id":"interview-demo","question":"答案为什么必须返回来源？"}
```

没有配置生成模型时，`answer_mode` 为 `retrieval_fallback`，回答只展示检索原文和来源，不伪造模型生成能力。另看 `retrieval_mode`：`tfidf_local`、`cloud_embedding_rerank`、`cloud_embedding` 或 `tfidf_fallback` 会反映本次实际链路。

也可以直接运行终端演示：

```bash
.venv/bin/python ecommerce_demo.py
```

录屏可直接照着 [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) 的 3 分钟时间轴操作和讲解。

## API

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/v1/health` | 健康检查 |
| GET | `/api/v1/health/live` | 仅检查进程是否可响应，不检查外部依赖 |
| GET | `/api/v1/health/ready` | 报告当前环境的可用范围；Pilot 未实现依赖会明确返回未就绪 |
| GET | `/api/v1/system/metrics/api` | 查看本进程 API 请求量、4xx/5xx 比例和延迟聚合；不返回请求或业务明细 |
| GET | `/api/v1/system/metrics/imports` | 查看导入尝试成功/失败率、等待队列深度和最老等待时间；需配置任务数据库 |
| GET | `/api/v1/system/metrics/ai` | 查看 RAG 无结果、降级、模型调用/Token，以及 `embedding_vector` / `query_response` 缓存聚合；不返回内容 |
| POST | `/api/v1/auth/login` | 管理员登录并建立 HttpOnly Cookie 会话 |
| GET / PUT | `/api/v1/auth/profile` / `/api/v1/auth/profile/preferences` | 读取当前账号的安全资料摘要，并保存语言/主题偏好；不返回或存储联系方式正文、密码与令牌 |
| GET | `/api/v1/agents/platform` | 查看多 Agent 执行引擎、运行时和持久化状态 |
| GET | `/api/v1/agents` | 查看版本化 Agent、职责 Skill 与最小工具权限 |
| GET | `/api/v1/workflows` | 查看固定工作流定义；草稿、校验、版本差异与发布另有受控接口 |
| GET | `/api/v1/agent-runs` | 查看白名单运行摘要与步骤轨迹 |
| POST | `/api/v1/chat` | 意图路由、问答和工具调用 |
| POST | `/api/v1/documents` | 上传 UTF-8 TXT |
| GET | `/api/v1/documents` | 查看文档 |
| GET | `/api/v1/products` | 关键词查询模拟商品 |
| GET | `/api/v1/products/{product_id}` | 按编号查询模拟商品 |
| GET | `/api/v1/orders/{order_id}` | 按编号查询模拟订单 |

旧版 `/health`、`/chat`、`/documents` 路径仍保留兼容。

## 自动检查与受控基准

运行自动检查：

```bash
zsh backend/scripts/run_stability_release_checks.sh
```

该入口会显式覆盖本机 Pilot 的`.env`，以`test`公开合成配置（包括强制
`QA_CORE_CATALOG_SOURCE=bundled`）执行全量回归、静态检查和 Mock Agent→Tool
烟测、短时响应缓存并发合并和 Connector 有界负载；不会连接 Pilot PostgreSQL、调用 DeepSeek 或消耗额度。不要在已配置 Pilot
的终端直接裸跑`unittest discover`，否则环境变量可能让隔离测试误用 Pilot 配置。

运行本地基准：

```bash
cd backend && ../.venv/bin/python -m benchmarks.run_benchmark
```

最新固定样本结果见 [`backend/benchmarks/results/latest.json`](backend/benchmarks/results/latest.json)。该脚本使用 20 条检索问题和 25 条规则路由问题；这些数字只用于本地回归，不代表生产回答准确率、真实用户满意度、云端模型质量、并发能力或 SLA。30 轮 Token 对比也是模拟文本量，不是实际 API 账单。

配置百炼后，可以显式运行真实云端固定样本评测：

```bash
cd backend && RUN_BAILIAN_BENCHMARK=1 ../.venv/bin/python -m benchmarks.run_cloud_benchmark
```

该脚本会产生真实调用，只在确认免费额度后运行；若任一问题发生降级，脚本不会把结果写成云端指标。

2026-08-12 的可复核结果见 [`backend/benchmarks/results/cloud_latest.json`](backend/benchmarks/results/cloud_latest.json)：5 篇单段公开演示文档、20 条固定人工标注问题全部命中标注来源 Top-1；本次在线检索平均 524.41ms，P95 599.30ms，不含离线索引和答案生成。由于语料只有 5 篇且有效候选覆盖全部文档，该结果只证明当前云端链路和固定样本回归通过，不能证明 Embedding 召回增益、Rerank 增益、回答准确率或生产 SLA。

## 可选阿里云百炼检索

项目已为低配置电脑保留本地模式。接入百炼时：

```bash
cp .env.example .env
```

只在本机 `.env` 填写：

```env
RAG_PROVIDER=auto
DASHSCOPE_API_KEY=你的通用百炼Key
BAILIAN_API_HOST=https://llm-你的WorkspaceId.cn-beijing.maas.aliyuncs.com
```

`BAILIAN_API_HOST` 是创建 Key 后弹窗里的 API Host。代码会分别生成 Embedding 的 `/compatible-mode/v1/embeddings` 和 Rerank 的 `/compatible-api/v1/reranks`，不会错误复用同一路径。

先用两次小请求验证配置：

```bash
cd backend && ../.venv/bin/python -m scripts.verify_bailian
```

旧版 macOS 上的 Python 可能没有自动绑定系统根证书；本项目通过 `certifi` 显式加载可信 CA，并保持证书校验和主机名检查开启。若脚本仍返回 `network_error`，请检查 VPN、网络过滤或百炼域名连通性；不要用关闭 SSL 校验的方式绕过。

再重启服务。第一次知识问答会给现有文档生成向量，之后从本机 `backend/data/.cache/` 读取文档向量，只需继续向量化新问题。更换模型、向量维度或文档内容会自动产生新的缓存条目。

降级顺序：Rerank 失败保留 Embedding 排序；Embedding 失败回退 TF-IDF；没有 Key 时不发网络请求。响应会返回 `retrieval_mode`、`rerank_applied` 和固定类别的 `degraded_reason`，不会返回密钥或云端原始错误正文。

Embedding/Reranker 只负责检索，不等于最终大模型生成。需要生成式回答时，再单独配置 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`。

> 启用云端检索后，知识问题和上传文档片段会发送给阿里云百炼。只使用公开演示数据，不要上传公司、客户、订单或个人敏感资料。免费额度有期限，以百炼控制台为准。

## 项目结构

```text
frontend/            # 运营控制台源码（Vue 3 + Vite）
├── src/             # 视图、组件、设计令牌与 API 客户端
└── vite.config.js   # 构建产物直接写入 backend/app/static/
backend/             # 所有后端运行、验证和本地运行时代码
├── app/             # FastAPI、RAG、导入、权限和智能体服务
├── data/            # 公开合成数据与固定回归夹具
├── migrations/      # Alembic 迁移
├── tests/           # unittest 自动检查
├── scripts/         # 启动、运维、验收和演练入口
├── benchmarks/      # 固定本地回归口径
├── agent_skills/    # Agent 职责说明
└── pi-runtime/      # Pi RPC 本地运行时
docs/                # 项目说明、合同与历史证据（非业务代码）
```

### 运营控制台（前端）

页面由 `backend/app/static/` 下的构建产物直接提供，**运行时不需要 Node 或 npm**。
只有修改界面时才需要重建：

```bash
cd frontend && npm install && npm run build   # 产物写入 backend/app/static/
```

前端技术栈、设计令牌、交互约定与验收清单见
[`docs/project/FRONTEND_CONSOLE.md`](docs/project/FRONTEND_CONSOLE.md)。

## 为什么它是 NES-AI 的“前置演示”

这个项目聚焦一个可讲清楚的最小闭环：识别问题、选择知识或业务数据、保留来源、隔离会话、高风险操作转人工。NES-AI 后续平台化可以继续引入工作流、多 Agent、持久化、权限、多租户和更完整的评测，但那些能力应由 NES-AI 主仓库自身的代码与测试证明，而不是写进本仓库的完成清单。

## License

[MIT](LICENSE)
