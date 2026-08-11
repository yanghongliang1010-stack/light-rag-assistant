# NES-AI QA Core

[![CI](https://github.com/yanghongliang1010-stack/nes-ai-qa-core/actions/workflows/ci.yml/badge.svg)](https://github.com/yanghongliang1010-stack/nes-ai-qa-core/actions/workflows/ci.yml)

一个可在低配置 Mac 上运行的电商智能问答演示：用 FastAPI 提供接口，将问题路由到知识库、商品、订单、文档或人工确认流程，并以 `session_id` 隔离会话状态。

> **来源说明：** 本仓库是 2026 年根据 NES-AI 前置问答阶段的能力边界重新整理的独立开源演示版。它不是 2025 年的原始生产代码仓库，也不以 Git 提交时间证明 2025 年项目历史。仓库只证明当前公开代码可运行、可测试的能力。

无需 Docker，无需本地大模型；没有 API Key 也能完成全部本地演示。

## 已实现能力

| 场景 | 实现方式 | 数据边界 |
| --- | --- | --- |
| 知识问答 | TXT 切分、TF-IDF 检索、来源返回 | 无 Key 时只摘录检索原文；有 Key 时可选云端生成 |
| 商品查询 | 规则路由 + 本地只读商品工具 | `data/products.json` 模拟数据 |
| 订单查询 | 订单号识别 + 本地只读订单工具 | `data/orders.json` 模拟数据，不按姓名或手机号查询 |
| 文档管理 | 上传、列表、关键词搜索 | UTF-8 TXT，本地文件与 JSON 索引 |
| 人工确认 | 退款、退货、取消、改地址等高风险动作拦截 | 只提示人工核验，绝不修改订单或资金状态 |
| 会话状态 | `session_id` 隔离并保留最近 8 轮记录；仅商品/订单关键事实用于指代 | 历史轮次不送入回答链；进程重启后清空 |
| 指代消解 | 将“这个订单”“它的库存”等补全为最近实体编号 | 简单规则，不是通用语义指代模型 |

## 明确未实现

本仓库没有实现 Milvus、Java/Spring Boot、RocketMQ、多 Agent 协作、LoRA 微调、真实支付/订单写入、RBAC、多租户、生产级监控或生产 SLA。这些能力不能从本演示仓库推断出来。

## 请求流程

```mermaid
flowchart LR
    U[用户问题 + session_id] --> M[会话事实与简单指代消解]
    M --> R{可解释意图路由}
    R -->|knowledge_qa| K[TXT 切分 + TF-IDF 检索]
    R -->|product_query| P[只读商品工具]
    R -->|order_query| O[只读订单工具]
    R -->|document_management| D[文档列表/搜索/上传说明]
    R -->|human_confirmation| H[高风险动作拦截]
    K --> F{已配置 API Key?}
    F -->|否| E[检索原文 + 来源]
    F -->|是| L[兼容 Chat Completions 的云端模型]
    P --> A[结构化回答]
    O --> A
    D --> A
    H --> A
    E --> A
    L --> A
```

详细演进边界见 [`docs/ARCHITECTURE_EVOLUTION.md`](docs/ARCHITECTURE_EVOLUTION.md)。

## 3 分钟启动

需要 Python 3.10 或更高版本。下面的方式适合 Intel Mac，无需安装 Docker。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8010
```

浏览器打开：

```text
http://127.0.0.1:8010/docs
```

健康检查：

```bash
curl http://127.0.0.1:8010/api/v1/health
```

返回 `llm_required: false` 表示没有 API Key 也能演示。

## 最短演示路径

先在 Swagger 使用 `POST /api/v1/documents` 上传 `data/ecommerce_faq.txt`，再依次调用 `POST /api/v1/chat`。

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

没有配置模型时，`answer_mode` 为 `retrieval_fallback`，回答只展示正相关本地原文和来源，不伪造模型生成能力。

也可以直接运行终端演示：

```bash
.venv/bin/python ecommerce_demo.py
```

## API

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/v1/health` | 健康检查 |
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
.venv/bin/python -m unittest discover -s tests -v
```

当前 53 项 `unittest` 覆盖路由优先级、商品/订单只读查询、会话隔离、关键事实、指代消解、无 Key 兜底、文档检索、来源字段和版本化接口。

运行本地基准：

```bash
.venv/bin/python benchmarks/run_benchmark.py
```

最新固定样本结果见 [`benchmarks/results/latest.json`](benchmarks/results/latest.json)。该脚本使用 20 条检索问题和 25 条规则路由问题；这些数字只用于本地回归，不代表生产回答准确率、真实用户满意度、云端模型质量、并发能力或 SLA。30 轮 Token 对比也是模拟文本量，不是实际 API 账单。

## 可选云端模型

不配置模型时项目自动使用检索式兜底。若要演示生成式回答：

```bash
cp .env.example .env
```

根据服务商官方文档填写 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL` 后重启服务。真实 Key 只放在本机 `.env`，不要提交到 GitHub。

## 项目结构

```text
app/
├── main.py          # /api/v1 接口与旧路径兼容
├── service.py       # 路由后的业务编排
├── routing.py       # 五类可解释意图路由
├── commerce.py      # 商品和订单只读数据适配器
├── memory.py        # 会话隔离、关键事实、简单指代消解
├── chat.py          # 云端模型调用与无 Key 检索兜底
├── retrieval.py     # 轻量 TF-IDF 检索
├── document_store.py
├── tools.py
└── schemas.py
data/
├── products.json
├── orders.json
└── ecommerce_faq.txt
benchmarks/          # 固定本地回归口径
docs/                # 使用说明与架构演进边界
tests/               # unittest 自动检查
ecommerce_demo.py    # 无 Key 多轮演示
```

## 为什么它是 NES-AI 的“前置演示”

这个项目聚焦一个可讲清楚的最小闭环：识别问题、选择知识或业务数据、保留来源、隔离会话、高风险操作转人工。NES-AI 后续平台化可以继续引入工作流、多 Agent、持久化、权限、多租户和更完整的评测，但那些能力应由 NES-AI 主仓库自身的代码与测试证明，而不是写进本仓库的完成清单。

## License

[MIT](LICENSE)
