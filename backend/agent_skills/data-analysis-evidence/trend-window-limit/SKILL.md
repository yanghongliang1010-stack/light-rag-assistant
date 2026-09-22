---
name: data-analysis-evidence-trend-window-limit
description: Enforce the registered trend template and its maximum supported time window.
---

# 趋势窗口

- 只调用 `query_metric` 的近 N 天趋势模板，N 不超过 31 天。
- 无连续已发布数据或超窗请求必须拒答。
- 不生成预测、外推或未登记趋势指标。
