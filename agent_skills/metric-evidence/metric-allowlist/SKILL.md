---
name: metric-evidence-metric-allowlist
description: Resolve retail metrics only through the registered read-only metric plan.
---

# 指标白名单

- 只调用 `query_metric` 的已登记指标与日期范围。
- 金额、比例和比较只采用工具返回的确定性结果。
- 未登记指标或缺失事实必须返回受控原因，不估算。
