# 轻量知识库问答与工具调用助手

一个面向初学者的本地知识库问答项目：上传 TXT 文档后，程序会切分文本、检索相关内容，再将资料交给云端模型生成回答，并返回参考来源。

项目刻意保持轻量：不用 Docker、不运行本地大模型，也不做复杂前端或多 Agent。

> 想看逐步操作、接口示例和故障排查？请阅读[零基础详细使用说明](docs/使用说明.md)。

## 能做什么

- 上传 UTF-8 编码的 TXT 文档并保存到本地。
- 将文档切成小段，用 TF-IDF 文本向量和余弦相似度检索相关内容。
- 调用兼容 Chat Completions 的云端模型，根据检索资料回答问题。
- 返回回答使用的文本来源。
- 提供两个基础工具调用：查看已上传文档、按关键词搜索文档。
- 提供 FastAPI 自动接口页面，便于演示和测试。

## 架构

```mermaid
flowchart LR
    U[用户] --> API[FastAPI 接口]
    API --> DS[本地文档库]
    DS --> SP[文本切分]
    SP --> R[TF-IDF 检索器]
    API --> T[工具选择器]
    T -->|列出文档 / 搜索关键词| DS
    R --> C[云端模型 API]
    C --> A[回答 + 来源]
```

## 问答流程

```mermaid
sequenceDiagram
    participant U as 用户
    participant API as FastAPI
    participant R as 检索器
    participant L as 云端模型

    U->>API: 提交问题
    API->>API: 判断是否适合调用工具
    alt 询问文档列表或关键词搜索
        API-->>U: 返回真实工具结果
    else 普通知识库问题
        API->>R: 找出最相关的三段文本
        R-->>API: 文本段与来源
        API->>L: 问题 + 文本段
        L-->>API: 基于资料的回答
        API-->>U: 回答 + 参考来源
    end
```

## 演示

### 自动接口页面

![Swagger 接口总览](screenshots/01-swagger-home.png)

### 上传文档

![上传 TXT 后的成功结果](screenshots/02-upload-document.png)

### 工具调用结果

![列出文档工具的返回结果](screenshots/03-tool-or-chat-result.png)

## 本地启动

### 1. 进入项目目录

```bash
cd /Users/yanghongliang/Documents/Codex/2026-08-08/ai-llm-ai-agent-18-25k/light-rag-assistant
```

### 2. 安装依赖

首次使用时创建虚拟环境并安装依赖：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

### 3. 启动接口服务

```bash
.venv/bin/uvicorn app.main:app --reload --port 8010
```

在浏览器打开 `http://127.0.0.1:8010/docs`。本项目使用 8010 端口，因为这台电脑的 8000 端口已被其他本地服务占用。

### 4. 在接口页面中测试

1. 使用 `POST /documents` 上传 `data/rag_intro.txt`。
2. 使用 `GET /documents` 查看已上传的文件。
3. 使用 `POST /chat` 提问：

```json
{
  "question": "我上传了哪些文档？"
}
```

返回中的 `tool_name: "list_documents"` 表示系统实际调用了本地工具。

## 配置云端模型（可选）

没有配置 API Key 时，文档上传、列表和工具调用仍可使用；普通问答会提示缺少模型配置。

如需让云端模型生成回答：

1. 复制 `.env.example` 为 `.env`。
2. 按所选服务商的官方文档填写 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`。
3. 不要把 `.env`、真实 API Key 或私人文档提交到 GitHub。

配置完成后，也可以运行终端演示：

```bash
.venv/bin/python chat_demo.py
```

## 技术选型

| 用途 | 技术 | 选择原因 |
| --- | --- | --- |
| 编程语言 | Python 3 | 适合初学者，AI 应用生态完善。 |
| Web 接口 | FastAPI | 自动生成可测试的 Swagger 页面。 |
| 文本检索 | TF-IDF + 余弦相似度 | 无额外模型下载，能清楚展示文本向量检索原理。 |
| 文档存储 | 本地文件 + JSON 索引 | 不需要数据库或 Docker，适合小型练习项目。 |
| 云端回答 | 兼容 Chat Completions 的 API | 不在本机运行大模型，降低电脑配置要求。 |
| 自动检查 | Python `unittest` | 零额外测试依赖，覆盖切分、上传、来源和工具调用。 |

## 项目结构

```text
light-rag-assistant/
├── app/
│   ├── main.py            # FastAPI 入口
│   ├── retrieval.py       # 文本切分与检索
│   ├── document_store.py  # 本地文档保存与读取
│   ├── chat.py            # 云端模型问答
│   ├── tools.py           # 列表与关键词搜索工具
│   └── schemas.py         # 接口输入和输出格式
├── data/                  # 练习文档与本地上传数据
├── screenshots/           # README 演示截图
├── tests/                 # 自动检查
├── .env.example           # 配置模板，不含真实密钥
├── requirements.txt
└── README.md
```

## 运行自动检查

```bash
.venv/bin/python -m unittest discover -s tests -v
```

当前有 8 项自动检查，覆盖：文本切分、检索、文档上传和列表、问答来源字段、两个工具调用。

## 已知限制

- 当前仅支持 UTF-8 编码的 TXT 文件；PDF 和 Markdown 尚未实现。
- 检索使用基础 TF-IDF，不等同于生产环境常用的语义向量模型。
- 普通问答需要用户自行配置云端模型 API；项目不保存任何 API Key。
- 仅适合个人学习和小型本地知识库，不替代企业级权限、审计、多租户或高可用系统。
