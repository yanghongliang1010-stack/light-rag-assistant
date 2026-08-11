# NES-AI QA Core：3 分钟演示讲稿

这份时间轴用于本人录屏或面试现场演示。先启动服务并在浏览器打开 `http://127.0.0.1:8010/docs`，演示数据只使用仓库自带的公开模拟数据。

## 0:00—0:25：一句话介绍

“这是我把 NES-AI 前置问答阶段能力整理成的独立开源演示。它用 FastAPI 提供接口，支持知识问答、商品查询、订单查询、文档管理和高风险操作转人工；低配置电脑无需 Docker 和本地大模型也能运行。”

## 0:25—0:50：讲清架构

打开 README 的模块架构图：请求先经过意图路由和会话事实管理，再进入知识检索或只读业务工具。RAG 可以使用本地 TF-IDF，也可以调用百炼 `text-embedding-v4` 与 `qwen3-rerank`；云端失败时按层降级，并在响应里返回真实采用的检索模式。

## 0:50—1:25：商品查询与多轮追问

在 `POST /api/v1/chat` 依次提交：

```json
{"session_id":"interview-demo","question":"轻羽降噪耳机多少钱？"}
```

```json
{"session_id":"interview-demo","question":"它的库存还有多少？"}
```

指出第二次响应的 `resolved_question` 自动补入商品编号，且 `tool_name` 表明价格和库存来自只读商品工具，而不是模型猜测。

## 1:25—1:55：订单查询与工具权限

继续提交：

```json
{"session_id":"interview-demo","question":"订单 ORD-10001 的物流到哪里了？"}
```

```json
{"session_id":"interview-demo","question":"这个订单可以退款吗？"}
```

说明查询通过只读订单工具完成；退款属于写操作，系统返回 `needs_human_confirmation: true`，代码没有修改订单或资金的接口。

## 1:55—2:25：RAG、来源与降级

先上传 `data/ecommerce_faq.txt`，再询问“资料没有答案时系统怎么处理？”展示：

- `sources` 返回具体来源；
- `retrieval_mode` 表明本次走 TF-IDF、完整云端链路或降级链路；
- 未启用生成模型时只摘录检索原文，不伪造模型回答。

## 2:25—2:50：测试与评测

展示以下命令及结果文件：

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python benchmarks/run_benchmark.py
```

说明当前有 75 项单元测试。云端结果保存逐题来源排名、Hit@K、MRR 和在线检索时延；20 条云端问题只是固定小样本功能回归，不代表生产准确率或 SLA。

## 2:50—3:00：收尾

“这个仓库重点证明的是我能把路由、工具、会话、RAG、云端模型接入、降级、测试和文档做成一个可复跑闭环。Milvus、多 Agent、RBAC 和生产级监控属于 NES-AI 主项目，不在这个演示仓库中冒充完成。”
