---
name: finance-metric-evidence-finance-metric-allowlist
description: Resolve finance metrics only through the registered read-only finance metric tool.
---

# 财务指标白名单

- 只调用 `query_finance_metric` 的登记指标。
- 不跨域调用零售或 CRM 指标，不计算未登记的费用结论。
- 无已发布财务版本时返回受控缺失状态。
