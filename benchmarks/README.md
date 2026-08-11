# 本地受控基准

运行：

```bash
.venv/bin/python benchmarks/run_benchmark.py
```

脚本固定评测 20 条轻量检索问题、25 条规则路由问题，并对 30 轮模拟对话做“全量文本”和“摘要 + 最近 6 轮”的 Token 文本量对比。结果写入 `results/latest.json`。

边界：这是可重复的本地功能回归，不是生产流量，不调用云端模型，也不代表回答准确率、用户满意度、并发能力、实际 API 费用或 SLA。运行时会话实现保留最近 8 轮和关键事实；Token 对比只是独立模拟口径。

## 百炼真实模型固定样本评测

确认 `.env`、免费额度和“用完即停”后，显式运行：

```bash
RUN_BAILIAN_BENCHMARK=1 .venv/bin/python benchmarks/run_cloud_benchmark.py
```

脚本使用相同的 20 条人工标注问题，先对 5 篇文档做一次强制冷启动向量化并单独记录离线索引耗时，再记录 `text-embedding-v4 + qwen3-rerank` 在线检索的 Hit@1、Hit@3、MRR@3、平均/P95 响应时延。结果单独写入 `results/cloud_latest.json`，并保留逐题来源排名供复核。任一请求降级时脚本立即退出，不把 TF-IDF 或仅 Embedding 的结果混写成完整云端链路指标。

它仍然是固定演示语料上的小样本评测，不能描述为生产问题解决率、真实客户准确率或 SLA。

当前公开结果使用 5 篇单段文档，因此 `RAG_CANDIDATE_K=20` 的实际有效候选只有 5，Rerank 会看到全部语料。结果文件会同时记录请求候选数和有效候选数；20/20 只能表述为“固定小样本来源命中”，不能用于证明 Embedding 召回或 Rerank 带来的提升。
