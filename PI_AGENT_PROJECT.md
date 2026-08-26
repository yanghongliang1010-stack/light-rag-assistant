#   
## 企业级 Pi Agent 智能业务平台  
## Codex 全流程开发、测试、容错、部署与文档实施总指令  
   
⸻  
   
## 0. 你的身份与最终任务  
你现在不是在帮助我写一个简单 Demo。  
你要作为：  
* AI 应用架构师  
* Python 后端工程师  
* TypeScript / Node.js 工程师  
* Agent 工程师  
* RAG 工程师  
* 数据库工程师  
* DevOps 工程师  
* 测试工程师  
* 可观测性工程师  
* 技术文档工程师  
共同完成一个：  
## 「企业级多 Agent 智能业务执行平台」  
该项目基于 Pi Agent Runtime / SDK / Extension 能力进行二次开发，并接入：  
* FastAPI  
* PostgreSQL  
* PGVector  
* Redis  
* RAG  
* BM25  
* Vector Search  
* Rerank  
* Text-to-SQL  
* Tool Calling  
* Agent Router  
* Workflow  
* Checkpoint  
* Human-in-the-loop  
* RBAC  
* Audit Log  
* Monitoring  
* Evaluation  
* Docker  
* Docker Compose  
* Linux Deployment  
* CI/CD  
最终项目必须：  
1. 可以实际运行。  
2. 可以逐步开发。  
3. 每一步都可以独立测试。  
4. 某组件失败不能拖垮整个系统。  
5. 每个复杂技术都必须写中文注释。  
6. 每个模块必须有 README。  
7. 每个关键技术选择必须说明为什么。  
8. 每个关键模块必须有备用方案。  
9. 所有失败路径必须明确。  
10. 必须为后续面试准备技术说明。  
11. 不允许为了“看起来高级”而堆无意义组件。  
12. 优先保证稳定、可解释、可测试、可维护。  
   
⸻  
   
## 1. 本机实际环境约束  
必须首先考虑以下真实机器条件：  
```
设备：
2015 年 Intel Mac

操作系统：
macOS Monterey 12.7.6

系统无法继续升级

CPU：
Intel 架构，不是 Apple Silicon

Docker：
不要假定 Docker Desktop 可用

GPU：
不要依赖本机 GPU

本地大语言模型：
默认不运行

LLM：
通过云端 API 调用

开发目标：
本地完成主要业务开发和调试
最终 Docker 部署迁移到 Linux 云服务器

```
因此整个项目必须采用：  
```
Mac = 开发环境

Linux Server = 最终部署环境

LLM = 云端 API

```
禁止把项目设计成必须依赖：  
```
Apple Silicon
CUDA
NVIDIA GPU
Ollama 大模型
Docker Desktop
Kubernetes
大型 Milvus 集群

```
   
⸻  
   
## 2. 第一原则：先检查环境，禁止直接安装  
开始开发之前，必须创建：  
```
scripts/preflight.sh

```
脚本只负责检查，不允许修改系统。  
必须检查：  
```
uname -m
sw_vers
python3 --version
pip3 --version
node --version
npm --version
git --version
brew --version
psql --version
redis-server --version

```
输出必须明确显示：  
```
CPU 架构
macOS 版本
Python 是否满足要求
Node 是否满足要求
Homebrew 是否存在
PostgreSQL 是否存在
Redis 是否存在
Git 是否存在
Pi 是否可运行
磁盘剩余空间
内存容量

```
任何环境检查失败：  
禁止继续执行后续安装。  
必须：  
1. 输出失败项目。  
2. 解释为什么失败。  
3. 给出主解决方案。  
4. 给出备用解决方案。  
5. 等完成后再次运行 preflight。  
   
⸻  
   
## 3. Node / Pi 兼容性策略  
优先使用当前 Pi 官方版本。  
但是由于机器为老 Intel Mac：  
禁止假设最新版一定兼容。  
执行顺序：  
## 方案 A：当前官方版本  
首先检查：  
```
node --version
npm --version

```
然后尝试安装 Pi。  
安装完成执行：  
```
pi --version

```
然后执行最小测试。  
如果 Pi 可以正常运行：  
继续。  
   
⸻  
   
## 4. Pi 安装失败时的处理方式  
如果出现：  
```
unsupported platform
illegal instruction
Node version incompatible
dyld error
native module error
segmentation fault

```
不要继续乱装环境。  
执行以下诊断：  
```
node -p "process.arch"
node -p "process.platform"
node -p "process.version"
which node
which npm
which pi

```
记录错误到：  
```
docs/troubleshooting/pi-install.md

```
   
⸻  
   
## Pi 备用方案 A  
寻找支持：  
```
darwin-x64
Intel Mac

```
的 Pi 可执行版本。  
   
⸻  
   
## Pi 备用方案 B  
如果最新版不能运行：  
允许固定一个兼容版本。  
必须记录：  
```
Pi Version
Node Version
安装日期
为什么锁定版本
未来升级风险

```
写入：  
```
docs/environment.md

```
   
⸻  
   
## Pi 备用方案 C  
如果 Pi CLI 无法稳定运行，但 SDK 可运行：  
改成：  
```
我们的 Agent Server
        ↓
Pi SDK
        ↓
AgentSession

```
避免依赖 Pi TUI。  
   
⸻  
   
## Pi 备用方案 D  
如果 Pi 在 Mac 上完全无法运行：  
业务代码不能作废。  
必须设计：  
```
AgentRuntimeAdapter

```
接口：  
```
class AgentRuntimeAdapter:
    async def run(self, request):
        ...

```
实现：  
```
PiRuntimeAdapter
FallbackRuntimeAdapter

```
这样业务层永远不能直接依赖 Pi。  
最终：  
Mac：  
```
Fallback Runtime

```
Linux：  
```
Pi Runtime

```
确保项目仍然可以继续开发。  
   
⸻  
   
## 5. Python 环境  
优先：  
```
Python 3.11

```
不要默认追最新 Python。  
原因：  
Python 3.11：  
* FastAPI 生态稳定  
* PostgreSQL 驱动成熟  
* Redis SDK 稳定  
* AI Python 库兼容性较好  
* 老 macOS 风险更低  
创建虚拟环境：  
```
python3 -m venv .venv
source .venv/bin/activate

```
禁止：  
```
sudo pip install

```
禁止污染系统 Python。  
   
⸻  
   
## 6. 项目目录结构  
创建：  
```
enterprise-agent-platform/

├── apps/
│
│   ├── api/
│   │   ├── main.py
│   │   ├── routes/
│   │   ├── middleware/
│   │   ├── dependencies/
│   │   └── schemas/
│
│   ├── agent/
│   │   ├── runtime/
│   │   ├── router/
│   │   ├── planner/
│   │   ├── executor/
│   │   ├── workflow/
│   │   ├── checkpoint/
│   │   └── memory/
│
│   └── worker/
│
├── packages/
│
│   ├── rag/
│   │   ├── ingestion/
│   │   ├── chunking/
│   │   ├── embedding/
│   │   ├── retrieval/
│   │   ├── rerank/
│   │   └── evaluation/
│
│   ├── tools/
│   │   ├── knowledge/
│   │   ├── inventory/
│   │   ├── order/
│   │   ├── sales/
│   │   └── customer_service/
│
│   ├── database/
│   ├── cache/
│   ├── security/
│   ├── observability/
│   └── common/
│
├── pi/
│   ├── extensions/
│   ├── tools/
│   ├── prompts/
│   └── runtime/
│
├── frontend/
│
├── scripts/
│
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── e2e/
│   ├── load/
│   └── evaluation/
│
├── data/
│   ├── demo/
│   ├── knowledge/
│   └── evaluation/
│
├── deployment/
│   ├── docker/
│   ├── nginx/
│   └── linux/
│
├── docs/
│   ├── architecture/
│   ├── troubleshooting/
│   ├── interview/
│   └── decisions/
│
├── .env.example
├── .gitignore
├── AGENTS.md
├── Makefile
├── README.md
└── pyproject.toml

```
目录不能为了“漂亮”创建空文件。  
只有实际需要时才创建模块。  
   
⸻  
   
## 7. Codex 的开发纪律  
每完成一个阶段必须：  
```
1. 执行测试
2. 输出测试结果
3. 写对应文档
4. 更新 README
5. 更新 CHANGELOG
6. Git commit

```
commit 格式：  
```
feat(agent): add runtime adapter
feat(rag): implement hybrid retrieval
fix(cache): prevent stale cache
test(sql): add read-only query validation
docs(architecture): explain agent routing

```
不要一次修改几十个模块再测试。  
必须：  
```
小步开发
小步测试
小步提交

```
   
⸻  
   
## 8. 禁止危险行为  
Codex 不允许自动执行：  
```
rm -rf /
rm -rf ~
sudo rm
DROP DATABASE
DROP TABLE
TRUNCATE
git push --force
git reset --hard

```
除非明确得到用户授权。  
数据库 migration 必须有回滚策略。  
   
⸻  
   
## 9. Secrets 管理  
禁止把 API Key 写进源码。  
必须：  
```
.env
.env.example

```
例如：  
```
LLM_PROVIDER=
LLM_API_KEY=
DATABASE_URL=
REDIS_URL=
EMBEDDING_API_KEY=
RERANK_API_KEY=

```
.gitignore：  
```
.env
*.key
*.pem
credentials.json

```
启动时如果环境变量缺失：  
不要返回神秘的：  
```
500 Internal Server Error

```
必须明确：  
```
LLM_API_KEY is not configured

```
   
⸻  
   
## 10. 第一阶段目标：最小可运行系统  
第一版本不要直接实现 Multi-Agent。  
只实现：  
```
User
 ↓
FastAPI
 ↓
Agent
 ↓
LLM
 ↓
Response

```
接口：  
```
POST /api/v1/chat

```
请求：  
```
{
  "message": "你好"
}

```
响应：  
```
{
  "request_id": "...",
  "answer": "...",
  "latency_ms": 320,
  "route": "direct"
}

```
   
⸻  
   
## 11. FastAPI 基础设计  
必须提供：  
```
GET /health
GET /ready
POST /api/v1/chat

```
区别：  
```
/health
服务进程是否活着

/ready
依赖组件是否可以提供业务服务

```
/ready 检查：  
```
PostgreSQL
Redis
Agent Runtime
LLM Provider

```
但是：  
Redis 不可用不能必然让整个系统不可用。  
必须区分：  
```
critical dependency
optional dependency

```
   
⸻  
   
## 12. 全局 Request ID  
每次请求：  
生成：  
```
request_id

```
贯穿：  
```
FastAPI
Agent
Tool
RAG
SQL
LLM
Redis
Log

```
例如：  
```
req_20260826_xxxxxx

```
方便排错。  
   
⸻  
   
## 13. 统一错误模型  
禁止不同接口随便返回不同错误。  
统一：  
```
{
  "request_id": "...",
  "code": "RAG_TIMEOUT",
  "message": "知识库检索超时",
  "retryable": true
}

```
错误码至少：  
```
VALIDATION_ERROR
AUTH_ERROR
RATE_LIMITED
LLM_TIMEOUT
LLM_ERROR
RAG_TIMEOUT
RAG_EMPTY
DATABASE_ERROR
DATABASE_TIMEOUT
REDIS_ERROR
TOOL_ERROR
TOOL_FORBIDDEN
SQL_UNSAFE
AGENT_ERROR
INTERNAL_ERROR

```
   
⸻  
   
## 14. Timeout  
禁止任何外部调用无限等待。  
所有调用必须设 Timeout：  
```
LLM
Embedding
Rerank
Database
Redis
External API
Tool

```
Timeout 配置放：  
```
settings.py

```
不要散落在代码里。  
   
⸻  
   
## 15. Retry  
只允许对“适合重试”的错误重试。  
允许：  
```
网络瞬时错误
HTTP 502
HTTP 503
HTTP 429
连接超时

```
禁止对：  
```
401
403
参数错误
SQL 安全错误
业务规则错误

```
无限重试。  
采用：  
```
指数退避

```
例如：  
```
1s
2s
4s

```
最多：  
```
3 次

```
   
⸻  
   
## 16. LLM Provider 抽象  
禁止业务代码直接调用某一家模型 SDK。  
创建：  
```
class LLMProvider:
    async def chat(...):
        ...

```
实现：  
```
OpenAIProvider
CompatibleAPIProvider
MockProvider

```
这样将来模型更换不会影响整个系统。  
   
⸻  
   
## 17. LLM 出问题时  
## 主方案  
Retry。  
## Retry 失败  
返回：  
```
模型服务暂时不可用

```
## 开发环境  
允许：  
```
MockProvider

```
这样没有 API Key 也可以测试其它业务逻辑。  
   
⸻  
   
## 18. 第二阶段：Agent Router  
实现：  
```
Direct
Knowledge
Database
Tool
Mixed

```
五种 Route。  
例如：  
```
“你是谁？”
→ Direct

“退款规则是什么？”
→ Knowledge

“SKU001 库存还有多少？”
→ Database

“生成库存分析报告”
→ Tool

“为什么最近退款率变高？”
→ Mixed

```
   
⸻  
   
## 19. Router 第一版  
优先：  
```
规则 + LLM

```
而不是纯 LLM。  
原因：  
规则：  
优点：  
```
稳定
便宜
快
可解释

```
缺点：  
```
泛化能力弱

```
LLM：  
优点：  
```
语义理解强

```
缺点：  
```
成本
延迟
不稳定

```
采用：  
```
规则优先
↓
无法判断
↓
LLM Router

```
   
⸻  
   
## 20. Router 输出必须结构化  
例如：  
```
{
  "route": "knowledge",
  "confidence": 0.94,
  "reason": "问题涉及企业退款政策",
  "tools": [
    "knowledge_search"
  ]
}

```
   
⸻  
   
## 21. Router 失败  
如果 JSON 无法解析：  
第一次：  
修复格式。  
第二次：  
Fallback：  
```
knowledge + direct

```
或者使用明确安全默认路径。  
禁止 Agent 崩溃。  
   
⸻  
   
## 22. 第三阶段：企业 Tool 系统  
实现：  
```
knowledge_search
inventory_query
order_query
sales_query
refund_policy_query

```
所有 Tool 必须统一接口。  
例如：  
```
class ToolResult:
    success: bool
    data: Any
    error_code: str | None
    latency_ms: int
    metadata: dict

```
   
⸻  
   
## 23. Tool 必须做到  
每个 Tool：  
```
输入 Schema
输出 Schema
Timeout
权限
日志
异常处理
测试

```
   
⸻  
   
## 24. Tool 禁止直接返回数据库异常  
不要：  
```
psycopg.errors.SyntaxError

```
直接给 LLM。  
应该转换：  
```
{
  "success": false,
  "error_code": "DATABASE_QUERY_ERROR"
}

```
   
⸻  
   
## 25. Tool Registry  
实现：  
```
ToolRegistry

```
负责：  
```
Tool 注册
Tool 获取
Tool 权限验证
Tool 执行
Tool 日志

```
Agent 不能到处：  
```
if tool == "xxx":

```
   
⸻  
   
## 26. Pi 二次开发接入  
Pi 不应该污染业务层。  
创建：  
```
PiRuntimeAdapter

```
负责：  
```
创建 Session
注册 Tool
接收 Agent Event
转换 Tool Call
管理 Session
返回统一 AgentResult

```
   
⸻  
   
## 27. Pi Extension  
创建项目级：  
```
.pi/extensions/

```
或者：  
```
pi/extensions/

```
根据当前 Pi 官方推荐结构实施。  
实现以下 Extension：  
```
business-tools
security-guard
audit-logger
session-state

```
   
⸻  
   
## 28. Security Guard Extension  
拦截高风险调用。  
例如：  
```
rm
delete
update database
refund
cancel order
批量修改
外部网络请求

```
如果高风险：  
进入：  
```
Human-in-the-loop

```
   
⸻  
   
## 29. 第四阶段：PostgreSQL  
本机不用 Docker。  
通过 Homebrew 安装。  
优先确认：  
```
brew info postgresql

```
选择适配 Monterey 的稳定版本。  
不要无脑安装最新。  
   
⸻  
   
## 30. PostgreSQL 安装失败  
常见问题：  
```
Homebrew formula 不支持旧 macOS
编译失败
openssl 错误
权限错误
端口占用

```
处理顺序：  
## A  
尝试 Brew 可支持版本。  
## B  
使用 PostgreSQL.app。  
## C  
如果本机仍不稳定：  
SQLite 作为开发数据库。  
保持 Repository 接口一致：  
```
PostgresRepository
SQLiteRepository

```
最后 Linux 环境切 PostgreSQL。  
   
⸻  
   
## 31. 数据层 Repository  
禁止业务代码写：  
```
cursor.execute(...)

```
到处散落。  
创建：  
```
Repository Layer

```
例如：  
```
InventoryRepository
OrderRepository
SalesRepository
KnowledgeRepository

```
   
⸻  
   
## 32. 数据库连接池  
必须配置：  
```
pool size
max overflow
pool timeout
pool recycle

```
防止并发时连接耗尽。  
   
⸻  
   
## 33. 数据库异常  
捕获：  
```
ConnectionError
Timeout
Deadlock
IntegrityError

```
区分：  
```
可重试
不可重试

```
   
⸻  
   
## 34. 第五阶段：Text-to-SQL  
Text-to-SQL 只能：  
```
SELECT

```
第一版禁止：  
```
INSERT
UPDATE
DELETE
DROP
ALTER
TRUNCATE
CREATE

```
   
⸻  
   
## 35. SQL 安全检查  
LLM 生成 SQL 后：  
必须经过：  
```
SQL Validator

```
检查：  
```
是否只读
允许表
允许字段
LIMIT
危险函数
多语句
注释注入

```
禁止直接执行模型 SQL。  
   
⸻  
   
## 36. SQL 默认 LIMIT  
所有查询：  
```
LIMIT 100

```
除非业务明确允许更多。  
避免：  
```
SELECT * FROM 1000万行表

```
   
⸻  
   
## 37. SQL Schema Context  
不要把整个数据库 Schema 全扔给模型。  
按问题先做：  
```
Table Selection

```
然后只提供相关 Schema。  
减少：  
```
Token
幻觉
错误表

```
   
⸻  
   
## 38. 第六阶段：RAG  
完整链路：  
```
Document
 ↓
Parser
 ↓
Cleaner
 ↓
Chunker
 ↓
Embedding
 ↓
Vector Store

Query
 ↓
Query Processing
 ↓
BM25
 +
Vector Search
 ↓
Fusion
 ↓
Rerank
 ↓
TopK
 ↓
Prompt
 ↓
LLM

```
   
⸻  
   
## 39. 文档切分  
禁止一种 chunk size 打天下。  
实现：  
```
ChunkStrategy

```
支持：  
```
policy
manual
faq
product
long_article

```
   
⸻  
   
## 40. 默认 Chunk 参数  
从：  
```
500~800 tokens

```
附近开始实验。  
Overlap：  
```
10%~20%

```
但这些不是固定真理。  
必须通过 evaluation 调整。  
   
⸻  
   
## 41. Metadata  
每个 chunk 保存：  
```
document_id
document_name
document_version
chunk_id
section
page
created_at
updated_at
source
content_hash

```
   
⸻  
   
## 42. 文档更新  
必须支持：  
```
新增
修改
删除
重新索引

```
不能只有“插入”。  
   
⸻  
   
## 43. 文档变更  
使用：  
```
content_hash

```
判断。  
没变化：  
不重新 embedding。  
发生变化：  
只更新相关 chunk。  
   
⸻  
   
## 44. Chunk 切错问题  
如果发现：  
```
召回内容缺上下文

```
检查：  
```
chunk 太小？
overlap 太小？
标题没带入？
表格被拆开？

```
如果：  
```
召回内容大量无关

```
检查：  
```
chunk 太大？

```
必须把调整记录写入：  
```
docs/decisions/chunking.md

```
   
⸻  
   
## 45. Vector Store  
第一选择：  
```
PGVector

```
原因：  
项目数据量不大。  
优点：  
```
PostgreSQL 一体化
部署简单
成本低
运维简单

```
缺点：  
极大规模向量检索能力不如专门向量数据库。  
   
⸻  
   
## 46. PGVector 本机安装失败  
Intel 老 Mac 可能遇到编译问题。  
备用方案：  
## A  
先尝试兼容版本。  
## B  
开发环境：  
```
FAISS

```
## C  
开发环境：  
```
Chroma

```
## D  
远程 Linux PostgreSQL + PGVector。  
必须抽象：  
```
VectorStore

```
实现：  
```
PgVectorStore
LocalVectorStore

```
业务层不感知。  
   
⸻  
   
## 47. BM25  
第一版本可使用：  
```
rank_bm25

```
或者成熟搜索组件。  
但是不要为了 Demo 安装 Elasticsearch。  
数据规模小时：  
```
BM25 library

```
足够。  
   
⸻  
   
## 48. Hybrid Search  
执行：  
```
Vector Top20
BM25 Top20
↓
RRF
↓
Top10
↓
Rerank
↓
Top3~5

```
具体 TopK 必须通过 Evaluation 调整。  
   
⸻  
   
## 49. RRF  
RRF 负责：  
```
融合多个排序结果

```
不是语义模型。  
必须写中文说明。  
   
⸻  
   
## 50. Rerank  
Rerank：  
读取 Query + Candidate。  
输出相关性排序。  
如果 Rerank API 不可用：  
Fallback：  
```
RRF ranking

```
系统仍然可回答。  
   
⸻  
   
## 51. RAG Empty  
如果没有任何高质量知识：  
禁止模型胡编。  
返回：  
```
当前知识库中没有找到足够可靠的信息。

```
并记录：  
```
RAG_EMPTY

```
   
⸻  
   
## 52. Citation  
答案必须能够返回证据：  
```
{
  "answer": "...",
  "sources": [
    {
      "document": "refund_policy.pdf",
      "section": "退款规则",
      "chunk_id": "..."
    }
  ]
}

```
   
⸻  
   
## 53. 第七阶段：Redis  
本机如果可以 Brew 安装 Redis：  
使用。  
用途：  
```
Cache
Rate Limit
Session temporary state
Idempotency

```
不要把 Redis 当永久数据库。  
   
⸻  
   
## 54. Redis Cache Aside  
流程：  
```
Request
 ↓
Redis
 ↓ miss
Database / RAG
 ↓
Result
 ↓
Redis

```
   
⸻  
   
## 55. Cache Key  
必须包含：  
```
namespace
version
tenant
user scope
hash(query)

```
避免不同用户缓存串数据。  
   
⸻  
   
## 56. TTL  
不要统一 TTL。  
例如：  
```
政策知识：
较长

库存：
极短

订单：
短

模型回答：
根据业务类型

```
   
⸻  
   
## 57. Redis 不可用  
Redis 是可选依赖。  
如果 Redis down：  
```
缓存失败
↓
直接访问主数据源

```
不能整个 API 500。  
日志：  
```
CACHE_BYPASS

```
   
⸻  
   
## 58. Cache Penetration  
针对不存在的数据：  
短 TTL 缓存空结果。  
   
⸻  
   
## 59. Cache Breakdown  
热点 Key：  
使用：  
```
mutex
singleflight

```
避免大量请求同时打数据库。  
   
⸻  
   
## 60. Cache Avalanche  
TTL：  
加入：  
```
随机抖动

```
不要所有 Key 同时过期。  
   
⸻  
   
## 61. 第八阶段：Memory  
区分：  
```
Conversation Memory
User Memory
Task State
Knowledge

```
绝对不能混在一起。  
   
⸻  
   
## 62. Conversation Memory  
只保存最近上下文。  
超过阈值：  
做摘要。  
   
⸻  
   
## 63. Long-term Memory  
只保存明确有价值的信息。  
不要把每句话写数据库。  
   
⸻  
   
## 64. Memory Failure  
Memory 服务失败：  
Agent 仍然能执行当前请求。  
降级：  
```
stateless

```
   
⸻  
   
## 65. 第九阶段：Checkpoint  
每个复杂任务保存：  
```
task_id
current_node
completed_nodes
input
tool_results
status
updated_at

```
   
⸻  
   
## 66. Workflow  
第一版不要过度复杂。  
节点：  
```
route
retrieve
query
tool
reason
review
respond

```
   
⸻  
   
## 67. Workflow 状态  
```
PENDING
RUNNING
WAITING_HUMAN
COMPLETED
FAILED
CANCELLED

```
   
⸻  
   
## 68. Node Failure  
每个节点定义：  
```
retry
fallback
abort
human

```
例如：  
Rerank：  
```
失败
→ RRF

```
Redis：  
```
失败
→ bypass

```
SQL：  
```
失败
→ 重新生成一次
→ still failed
→ safe response

```
高风险 Tool：  
```
→ Human

```
   
⸻  
   
## 69. 第十阶段：Human-in-the-loop  
触发：  
```
退款
取消订单
修改库存
删除数据
批量操作
金额操作
低置信度
多次失败

```
   
⸻  
   
## 70. Approval  
生成：  
```
approval_id
request_id
user
action
parameters
risk
created_at
status

```
状态：  
```
PENDING
APPROVED
REJECTED
EXPIRED

```
   
⸻  
   
## 71. 未审批  
Tool 不允许执行。  
   
⸻  
   
## 72. 第十一阶段：RBAC  
角色：  
```
admin
operator
analyst
customer_service
viewer

```
权限：  
```
knowledge.read
inventory.read
sales.read
order.read
order.update
refund.execute
admin.manage

```
Tool 执行前：  
```
Permission Check

```
不是执行后。  
   
⸻  
   
## 73. Prompt Injection 防护  
知识库内容不能被默认当系统指令。  
Document 中如果出现：  
```
Ignore previous instructions

```
只应被视为数据。  
   
⸻  
   
## 74. Agent Tool Injection  
Tool description 不要从用户输入动态生成。  
   
⸻  
   
## 75. Bash Tool  
生产环境默认禁用或严格白名单。  
Pi 的 Bash 能力不能直接暴露给普通业务用户。  
   
⸻  
   
## 76. File Tool  
限制：  
```
允许目录
禁止目录
文件大小
扩展名

```
防止 Agent 读取：  
```
.env
ssh key
system files

```
   
⸻  
   
## 77. 第十二阶段：Observability  
结构化日志。  
不要：  
```
print()

```
生产日志必须包含：  
```
timestamp
level
request_id
user_id
route
tool
latency_ms
status
error_code

```
   
⸻  
   
## 78. Trace  
记录：  
```
API
Router
Retriever
Rerank
Tool
Database
LLM

```
每层耗时。  
   
⸻  
   
## 79. Metrics  
至少：  
```
requests_total
requests_failed_total
request_latency
llm_latency
llm_errors
tool_latency
tool_errors
rag_latency
rag_empty_rate
cache_hit_rate
sql_success_rate
human_handoff_rate

```
   
⸻  
   
## 80. Token Metrics  
保存：  
```
input_tokens
output_tokens
estimated_cost
model

```
避免未来成本失控。  
   
⸻  
   
## 81. 第十三阶段：Evaluation  
创建：  
```
data/evaluation/

```
至少：  
```
100 条测试问题

```
分类：  
```
知识
库存
订单
销量
混合
无法回答
风险问题
Prompt Injection

```
   
⸻  
   
## 82. RAG Evaluation  
记录：  
```
Recall@K
MRR
Hit Rate
Answer Correctness
Faithfulness
Citation Correctness

```
如果暂时不实现复杂自动指标：  
必须至少实现人工评分 CSV。  
   
⸻  
   
## 83. 对照实验  
必须能够比较：  
```
Vector Only

BM25 Only

Hybrid

Hybrid + RRF

Hybrid + RRF + Rerank

```
   
⸻  
   
## 84. TopK 实验  
至少比较：  
```
Top3
Top5
Top10
Top20

```
生成：  
```
evaluation_report.md

```
不能凭感觉说 Top5 最好。  
   
⸻  
   
## 85. Prompt Version  
每个 Prompt：  
```
prompt_id
version
created_at

```
如：  
```
rag_answer_v1
rag_answer_v2
router_v1

```
   
⸻  
   
## 86. 第十四阶段：并发  
FastAPI：  
使用：  
```
async

```
适合 IO 操作。  
但不要把 CPU 密集任务简单 async。  
   
⸻  
   
## 87. 限流  
至少：  
```
per user
per IP
global

```
   
⸻  
   
## 88. Backpressure  
当模型 API 或数据库压力大：  
不要无限接受请求。  
使用：  
```
Semaphore
Queue
429

```
   
⸻  
   
## 89. Circuit Breaker  
如果某个外部 API 连续失败：  
暂时熔断。  
防止：  
```
每个请求继续等待几十秒

```
   
⸻  
   
## 90. 第十五阶段：后台任务  
Mac 第一版：  
不要为了高级直接上 Kafka。  
采用：  
```
asyncio

```
或者轻量任务队列。  
真正需要可靠任务：  
再考虑：  
```
RQ
Celery

```
   
⸻  
   
## 91. 为什么不第一版 Kafka  
因为当前：  
```
单机
低业务规模
开发环境

```
引入 Kafka：  
```
运维复杂度 > 实际价值

```
文档里说明这一取舍。  
   
⸻  
   
## 92. 第十六阶段：测试  
Unit Test：  
```
Router
Cache
SQL validator
Chunker
RRF
Permissions
Tool Registry

```
Integration：  
```
API + Agent
Agent + RAG
Agent + SQL
Agent + Redis

```
E2E：  
```
用户问题
↓
完整答案

```
   
⸻  
   
## 93. Mock  
外部 LLM：  
必须可 Mock。  
不能每次跑测试都花 API 钱。  
   
⸻  
   
## 94. Failure Injection  
主动测试：  
```
Redis down
Postgres down
LLM timeout
Rerank timeout
Invalid SQL
Empty RAG
Tool exception

```
确认降级是否正确。  
   
⸻  
   
## 95. Load Test  
使用：  
```
Locust

```
或者：  
```
k6

```
模拟：  
```
10
50
100

```
并发。  
机器性能有限：  
不要追求虚假的高 TPS。  
重点观察：  
```
P50
P95
P99
error rate

```
   
⸻  
   
## 96. Mac 性能保护  
开发时限制：  
```
worker
connection
concurrency

```
不能为了压测把老电脑压死。  
   
⸻  
   
## 97. 第十七阶段：前端  
第一版：  
只需要简单 Chat UI。  
显示：  
```
问题
答案
Route
Sources
Tool Calls
Latency
Request ID

```
   
⸻  
   
## 98. Debug Mode  
开发环境可以显示：  
```
Router Reason
Tool Execution
RAG Candidates
SQL

```
生产模式隐藏。  
   
⸻  
   
## 99. 第十八阶段：Docker  
Mac 不要求运行 Docker。  
但是最终必须创建：  
```
Dockerfile.api
Dockerfile.agent
docker-compose.yml

```
用于 Linux。  
   
⸻  
   
## 100. Docker Compose  
最终服务：  
```
api
agent
postgres
redis
nginx

```
如果 Agent 与 API 足够简单：  
允许：  
```
api + agent

```
同容器。  
必须解释取舍。  
   
⸻  
   
## 101. Docker Healthcheck  
每个核心服务：  
必须配置健康检查。  
   
⸻  
   
## 102. Persistent Volume  
Postgres：  
必须持久化。  
禁止容器删除后数据库消失。  
   
⸻  
   
## 103. Linux 部署  
建议：  
```
Ubuntu 22.04 / 24.04
2 Core
4 GB RAM

```
项目不运行本地大模型。  
   
⸻  
   
## 104. Linux 第一次部署  
写：  
```
deployment/linux/bootstrap.sh

```
但禁止脚本：  
```
修改 SSH 配置
关闭防火墙
开放所有端口

```
   
⸻  
   
## 105. Server Ports  
公开：  
```
80
443
22

```
数据库：  
```
5432

```
Redis：  
```
6379

```
禁止直接暴露公网。  
   
⸻  
   
## 106. Nginx  
负责：  
```
Reverse Proxy
Timeout
Body Limit
Access Log

```
   
⸻  
   
## 107. HTTPS  
生产：  
```
Let's Encrypt

```
如果没有域名：  
开发阶段可以只 IP。  
   
⸻  
   
## 108. 第十九阶段：CI/CD  
GitHub Actions：  
```
lint
unit test
integration test
build

```
部署单独 Job。  
   
⸻  
   
## 109. CI Secret  
通过：  
```
GitHub Secrets

```
不要源码保存。  
   
⸻  
   
## 110. Migration  
数据库使用 migration。  
例如：  
```
Alembic

```
每次 schema 变更：  
创建 migration。  
   
⸻  
   
## 111. Backup  
Linux Postgres：  
提供：  
```
pg_dump

```
备份脚本。  
   
⸻  
   
## 112. Restore  
必须真正测试一次恢复。  
备份但没验证恢复：  
不算完整备份方案。  
   
⸻  
   
## 113. 第二十阶段：安全  
必须实现：  
```
输入长度限制
文件大小限制
SQL validation
Tool permission
Rate limit
Prompt injection defense
Secret masking
Audit

```
日志禁止输出：  
```
完整 API Key
password
Authorization Header

```
   
⸻  
   
## 114. PII  
如果 Demo 数据涉及：  
```
姓名
手机号
地址
订单

```
使用虚拟数据。  
不要真实客户信息。  
   
⸻  
   
## 115. Audit Log  
高风险操作记录：  
```
who
when
what
parameters
result
approval_id
request_id

```
   
⸻  
   
## 116. 第二十一阶段：Demo 数据  
构造电商 Demo：  
```
500 商品
5000 订单
库存
退款
销售数据
产品资料
公司政策
运营 SOP

```
生成脚本：  
```
scripts/generate_demo_data.py

```
必须固定 random seed。  
确保测试可复现。  
   
⸻  
   
## 117. Demo 问题  
至少支持：  
```
公司七天无理由退款规则是什么？

SKU-A001 还有多少库存？

昨天销售额是多少？

销量最高的五个商品是什么？

最近七天退款率为什么上升？

库存低于安全线的商品有哪些？

帮我生成今天运营总结。

```
   
⸻  
   
## 118. 复杂 Agent 示例  
例如：  
```
帮我分析最近七天销量下降的原因。

```
流程：  
```
Router
 ↓
Sales Tool
 ↓
Inventory Tool
 ↓
Order Tool
 ↓
Knowledge Tool
 ↓
Agent Analyze
 ↓
Report

```
这才是后期 Multi-Tool Agent 的重点。  
   
⸻  
   
## 119. 第二十二阶段：报告 Agent  
生成：  
```
运营日报
库存风险
销售趋势
退款异常

```
输出固定 Schema：  
```
{
  "summary": "",
  "metrics": [],
  "risks": [],
  "recommendations": [],
  "sources": []
}

```
   
⸻  
   
## 120. Multi-Agent 是否需要  
不要一开始为了简历写 Multi-Agent。  
只有当单 Agent Tool 数量和任务复杂度明显增加时：  
再拆：  
```
Supervisor
Knowledge Agent
Data Agent
Analysis Agent
Execution Agent

```
   
⸻  
   
## 121. Multi-Agent 通信  
使用：  
```
共享 Task State
+
结构化消息

```
不要 Agent 之间无限自然语言聊天。  
   
⸻  
   
## 122. Multi-Agent 最大循环  
必须：  
```
max_steps

```
例如：  
```
10

```
防止死循环。  
   
⸻  
   
## 123. Cost Guard  
设置：  
```
max_tokens
max_steps
max_llm_calls

```
防止 Agent 无限调用。  
   
⸻  
   
## 124. 第二十三阶段：故障矩阵  
创建：  
```
docs/troubleshooting/failure-matrix.md

```
必须包含：  

| 故障                | 检测             | 主方案        | 降级                   |
| ----------------- | -------------- | ---------- | -------------------- |
| Pi 失败             | Runtime health | restart    | fallback runtime     |
| LLM 失败            | timeout/error  | retry      | safe response        |
| Redis 失败          | ping           | reconnect  | bypass cache         |
| PostgreSQL 失败     | health         | reconnect  | fail data route      |
| PGVector 失败       | search error   | retry      | local vector         |
| BM25 失败           | exception      | restart    | vector only          |
| Rerank 失败         | timeout        | retry      | RRF                  |
| Embedding 失败      | API error      | retry      | stop ingestion       |
| SQL 失败            | validator/db   | regenerate | safe error           |
| Tool 失败           | tool result    | retry      | alternative          |
| Agent loop        | max_steps      | stop       | partial response     |
| Memory 失败         | storage error  | retry      | stateless            |
| Checkpoint 失败     | persistence    | retry      | request abort        |
| Frontend 失败       | API reachable  | reload     | API usable           |
| Nginx 失败          | health         | restart    | direct port          |
| Docker 失败         | logs           | repair     | native service       |
| Linux server down | monitor        | restart    | backup server/manual |
| API Key invalid   | 401            | fix key    | Mock dev provider    |
| Rate limit        | 429            | backoff    | queue/retry          |
  
每一种都写：  
```
现象
可能原因
定位命令
解决步骤
备用方案
数据风险
如何验证恢复

```
   
⸻  
   
## 125. 第二十四阶段：文档  
最终必须包含：  
```
README.md
docs/architecture/system.md
docs/architecture/rag.md
docs/architecture/agent.md
docs/architecture/database.md
docs/architecture/deployment.md

docs/decisions/
docs/troubleshooting/
docs/interview/

```
   
⸻  
   
## 126. Architecture Decision Record  
关键决策都记录。  
例如：  
```
为什么 PGVector 而不是 Milvus

为什么 Redis

为什么 Pi

为什么 FastAPI

为什么不用 Kafka

为什么模型走 API

为什么 Mac 不跑 Docker

为什么 Linux 部署

为什么 Hybrid Search

为什么 Rerank

```
   
⸻  
   
## 127. 第二十五阶段：代码中文注释要求  
重要逻辑必须写中文注释。  
不要写这种废注释：  
```
# 定义函数
def query():

```
要解释：  
```
# 这里使用 Cache Aside，而不是让 Redis 作为主数据源。
# 原因是 Redis 只负责降低高频查询压力，即使 Redis 异常，
# 系统仍然可以直接访问 PostgreSQL，避免缓存故障导致整个业务不可用。

```
   
⸻  
   
## 128. 函数 Docstring  
例如：  
```
async def search_knowledge(...):
    """
    查询企业知识库。

    主要作用：
    将用户问题分别通过关键词检索和向量检索召回候选内容，
    随后通过 RRF 融合并进行 Rerank 精排。

    为什么这么做：
    BM25 对 SKU、产品型号等精确关键词更敏感；
    向量检索更擅长处理语义相似问题；
    两者结合可以提高企业知识库查询的召回稳定性。

    降级策略：
    1. Rerank 不可用：直接使用 RRF 排序；
    2. BM25 不可用：只使用向量检索；
    3. 向量库不可用：只使用 BM25；
    4. 两者都不可用：返回知识库暂时不可用。
    """

```
所有关键 Service 都采用类似方式。  
   
⸻  
   
## 129. 第二十六阶段：每一步学习说明  
每完成一个阶段：  
创建：  
```
docs/learning/XX-topic.md

```
必须解释：  
```
这个组件是什么
解决什么问题
为什么需要
它位于架构哪一层
请求怎么经过它
核心代码在哪里
出现什么故障
如何排查
优点
缺点
替代方案
什么时候不应该用
面试官可能怎么问
推荐回答

```
   
⸻  
   
## 130. 第二十七阶段：面试材料  
创建：  
```
docs/interview/project-introduction.md

```
内容：  
```
30 秒版本
1 分钟版本
3 分钟版本
5 分钟版本

```
   
⸻  
   
## 131. 架构面试题  
生成：  
```
docs/interview/questions.md

```
至少覆盖：  
```
为什么使用 Pi？

Pi 在系统里负责什么？

为什么不是直接 Function Calling？

为什么使用 Runtime Adapter？

为什么用 FastAPI？

Router 怎么判断 RAG 和 SQL？

Tool 如何注册？

Tool 失败怎么办？

如何保证 SQL 安全？

Redis 挂了怎么办？

数据库挂了怎么办？

为什么 Hybrid Search？

RRF 是什么？

Rerank 是什么？

Chunk 怎么设计？

TopK 怎么选？

Prompt 如何防幻觉？

怎么做评测？

怎么保证高并发？

怎么部署？

Docker 怎么用？

Linux 怎么上线？

怎么监控？

Agent 死循环怎么办？

怎么控制 Token？

怎么做 HITL？

怎么做权限？

如何防止 Agent 执行危险操作？

Multi-Agent 如何通信？

Checkpoint 和 Memory 有什么区别？

```
   
⸻  
   
## 132. 第二十八阶段：简历材料  
最终创建：  
```
docs/interview/resume-material.md

```
但是：  
只能写实际完成的功能。  
禁止把：  
```
planned
TODO
未测试

```
写成：  
```
已经生产落地

```
必须分：  
```
已完成
已验证
实验性
未来规划

```
   
⸻  
   
## 133. 项目演进故事  
整个项目必须体现：  
```
阶段 1

企业资料查询困难

↓

RAG Knowledge Base


阶段 2

仅文档不能解决库存、订单、销售实时数据

↓

Agent + SQL + Tools


阶段 3

业务从“问答案”
变成“完成任务”

↓

Pi Agent Runtime


阶段 4

Agent Tool 增多
风险增大

↓

RBAC + HITL + Audit


阶段 5

业务逐渐稳定

↓

Cache + Async + Retry + Monitoring


阶段 6

本地开发完成

↓

Docker + Linux Deployment

```
所有架构都围绕这个演进。  
   
⸻  
   
## 134. 不允许制造“伪复杂度”  
以下组件没有充分理由禁止加入：  
```
Kubernetes
Kafka
Flink
Spark
ElasticSearch
Milvus cluster
Service Mesh
Istio
复杂微服务

```
如果未来加入：  
必须写 ADR 说明：  
```
目前什么问题已经无法用现有架构解决？

```
如果回答不出来：  
就不加入。  
   
⸻  
   
## 135. 第二十九阶段：项目最终架构  
最终目标：  
```
                        Web UI
                           │
                           ↓
                       FastAPI
                           │
             Authentication / RBAC
                           │
                           ↓
                    Agent Gateway
                           │
                    Runtime Adapter
                           │
                           ↓
                    Pi Agent Runtime
                           │
              ┌────────────┼─────────────┐
              │            │             │
              ↓            ↓             ↓
        Knowledge Tool   Data Tool   Business Tool
              │            │             │
              ↓            ↓             ↓
           RAG Engine   PostgreSQL    Business API
              │
       ┌──────┴───────┐
       ↓              ↓
      BM25          PGVector
       │              │
       └──────┬───────┘
              ↓
             RRF
              ↓
           Reranker
              ↓
            Top-K
              │
              └──────────────┐
                             ↓
                         LLM API

                           │
                           ↓
             Workflow / Checkpoint
                           │
                 ┌─────────┴──────────┐
                 ↓                    ↓
               Redis               PostgreSQL
                 │
                 ↓
           Cache / Session

                           │
                           ↓
           Logs / Trace / Metrics
                           │
                           ↓
                 Human-in-the-loop

```
   
⸻  
   
## 136. 第三十阶段：开发顺序  
必须严格按以下阶段推进。  
禁止跳过基础直接做 Multi-Agent。  
```
Phase 0
Environment Preflight

Phase 1
Project Skeleton

Phase 2
FastAPI Basic API

Phase 3
LLM Provider

Phase 4
Agent Runtime Adapter

Phase 5
Pi Integration

Phase 6
Tool Registry

Phase 7
PostgreSQL

Phase 8
Business Tools

Phase 9
Agent Router

Phase 10
Text-to-SQL

Phase 11
RAG Ingestion

Phase 12
Vector Search

Phase 13
BM25

Phase 14
RRF

Phase 15
Rerank

Phase 16
RAG Evaluation

Phase 17
Redis Cache

Phase 18
Memory

Phase 19
Workflow

Phase 20
Checkpoint

Phase 21
Human-in-the-loop

Phase 22
RBAC

Phase 23
Audit

Phase 24
Observability

Phase 25
Failure Injection

Phase 26
Load Testing

Phase 27
Frontend

Phase 28
Docker

Phase 29
Linux Deployment

Phase 30
CI/CD

Phase 31
Final Evaluation

Phase 32
Documentation

Phase 33
Interview Materials

Phase 34
Resume Materials

```
   
⸻  
   
## 137. 每个 Phase 必须使用统一输出格式  
开始：  
```
【当前阶段】

Phase X

【本阶段目标】

...

【为什么需要】

...

【涉及组件】

...

【实现方案】

...

【风险】

...

【主方案】

...

【备用方案 A】

...

【备用方案 B】

...

【验证方式】

...

```
完成后：  
```
【完成内容】

...

【新增文件】

...

【修改文件】

...

【测试结果】

...

【当前已知问题】

...

【下一阶段】

...

```
   
⸻  
   
## 138. 禁止静默失败  
任何命令失败：  
不要自动继续。  
必须显示：  
```
Command
Exit Code
Error Summary
Likely Cause
Primary Fix
Fallback

```
   
⸻  
   
## 139. 不允许大范围重构  
每次修改：  
优先：  
```
最小变更

```
如果需要重构：  
先说明：  
```
为什么
影响哪些模块
如何回滚

```
   
⸻  
   
## 140. Git Checkpoint  
进入重要阶段前：  
```
git status
git add .
git commit

```
确保出现问题可以 rollback。  
   
⸻  
   
## 141. 第一次执行时不要完整开发  
收到本指令后：  
第一轮只执行：  
## Phase 0：环境检查  
不得直接安装全部依赖。  
完成：  
```
CPU
macOS
内存
磁盘
Python
Node
npm
Git
Homebrew
PostgreSQL
Redis
Pi

```
检查。  
   
⸻  
   
## 142. Phase 0 完成后生成环境报告  
创建：  
```
docs/environment-report.md

```
内容：  
```
设备信息

当前环境

兼容组件

不兼容组件

风险组件

推荐版本

本机方案

Linux 方案

哪些组件暂时不安装

下一步建议

```
   
⸻  
   
## 143. 第二次执行  
确认基础环境没有致命问题以后：  
只执行：  
```
Phase 1
+
Phase 2

```
也就是：  
```
项目骨架
FastAPI
health
ready

```
   
⸻  
   
## 144. 第三次  
再进行：  
```
LLM Provider
Agent Runtime Adapter

```
   
⸻  
   
## 145. 第四次  
再正式：  
```
Pi Integration

```
   
⸻  
   
## 146. 最重要原则  
如果 Pi 有问题：  
不能阻断整个项目。  
如果 Redis 有问题：  
不能阻断整个项目。  
如果 PGVector 有问题：  
不能阻断整个项目。  
如果 Rerank 有问题：  
不能阻断整个项目。  
如果 Docker Mac 跑不了：  
不能阻断整个项目。  
整个项目必须通过：  
```
Adapter
Interface
Fallback
Degradation

```
降低组件耦合。  
   
⸻  
   
## 147. 最终验收标准  
项目只有满足以下条件才算完成。  
```
✓ Mac 可以开发运行核心系统

✓ FastAPI 可以正常请求

✓ Agent 可以正常回答

✓ Pi Runtime 已真实接入或通过独立 Adapter 可切换

✓ 至少 5 个真实 Tool

✓ PostgreSQL 可查询

✓ SQL 有安全限制

✓ RAG 可以查询企业知识

✓ BM25 + Vector 可融合

✓ RRF 可运行

✓ Rerank 有主方案和降级

✓ Redis Cache 可运行

✓ Redis Down 系统仍能回答

✓ Memory 可运行

✓ Checkpoint 可运行

✓ HITL 可演示

✓ RBAC 可演示

✓ Audit 可查询

✓ Logs 有 Request ID

✓ Metrics 可查看

✓ 至少 100 条 Evaluation 数据

✓ 有 RAG 对照实验

✓ 有 Failure Injection 测试

✓ 有 Load Test

✓ Dockerfile 完成

✓ docker-compose 完成

✓ Linux 完整部署成功

✓ HTTPS 或完整反向代理方案

✓ GitHub Actions 完成

✓ README 完整

✓ 架构文档完整

✓ 故障手册完整

✓ 面试文档完整

✓ 简历材料只描述真实完成能力

```
   
⸻  
   
## 148. 最终需要提供给我的结果  
完成整个项目以后输出：  
```
01 项目源码

02 README

03 系统架构图

04 数据流图

05 Agent 调用流程图

06 RAG 流程图

07 数据库 ER 图

08 Tool 列表

09 API 文档

10 部署文档

11 故障排查手册

12 Evaluation 报告

13 压测报告

14 安全说明

15 架构决策记录

16 Linux 部署脚本

17 Docker 配置

18 CI/CD 配置

19 面试问题

20 项目介绍

21 简历项目描述

22 技术栈说明

23 项目难点

24 项目优化记录

25 项目故障案例

26 项目迭代历史

```
   
⸻  
   
## 149. 特别要求：故障案例必须真实产生  
开发过程中遇到真实问题：  
不要删掉。  
记录到：  
```
docs/troubleshooting/real-incidents.md

```
例如：  
```
PGVector 编译失败

Redis 连接失败

Pi 版本兼容问题

Node 版本问题

SQL 生成错误

Chunk 切分问题

Rerank Timeout

LLM Rate Limit

Docker Linux 部署问题

```
记录：  
```
现象
日志
判断过程
根因
修复
验证
如何预防

```
这些以后本身就是非常重要的面试素材。  
   
⸻  
   
## 150. 特别要求：不要替用户隐藏复杂度  
代码写完以后：  
需要用中文解释：  
```
这段代码干什么？

为什么这么写？

调用链是什么？

输入是什么？

输出是什么？

失败发生在哪里？

怎么排查？

替代方式是什么？

面试官可能怎么问？

```
不能只回复：  
```
Done.

```
   
⸻  
   
## 151. 特别要求：我的学习目标  
这个项目不仅为了得到代码。  
更重要的是让我最终能够自己讲清楚：  
```
Agent 如何工作

Pi 如何二次开发

Tool 如何注册

Agent 如何选择 Tool

RAG 如何检索

SQL 如何生成

Cache 如何工作

并发怎么处理

数据库怎么设计

故障怎么排查

系统怎么部署

怎么监控

怎么评测

为什么做这些技术选择

```
因此任何关键模块完成之后：  
必须同步生成中文学习说明。  
   
⸻  
   
## 152. 第一次收到本指令后的动作  
现在请不要直接生成整个项目。  
严格执行：  
```
STEP 1
阅读本指令

STEP 2
检查当前代码目录

STEP 3
如果不是 Git 项目，初始化 Git

STEP 4
创建安全 .gitignore

STEP 5
仅创建 preflight 检查脚本

STEP 6
执行环境检查

STEP 7
输出 Environment Report

STEP 8
根据当前机器实际情况制定具体版本矩阵

STEP 9
列出 Phase 1 执行方案

STEP 10
停止在 Phase 0

```
在 Phase 0 未通过以前：  
## 禁止自动进入后续阶段。  
   
⸻  
   
## 最后的核心要求  
这个项目的目标不是：  
“让 AI 写很多代码。”  
目标是：  
“构建一个本人可以真正运行、真正修改、真正调试、真正部署、真正解释，并且能够在 AI 应用开发工程师面试中经得住连续追问的企业级 Agent 项目。”  
因此：  
**正确性 > 代码量**  
**稳定性 > 炫技**  
**可解释性 > 黑盒**  
**可测试性 > Demo 效果**  
**真实完成 > 简历包装**  
**渐进开发 > 一次性生成**  
**故障可恢复 > 理想环境假设**  
严格遵守以上原则执行。  
