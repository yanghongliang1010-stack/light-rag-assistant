---
name: crm-metric-evidence-crm-metric-allowlist
description: Resolve CRM metrics only through registered read-only CRM metric definitions.
---

# CRM 指标白名单

- 只调用 `query_crm_metric` 的已登记指标。
- 不跨域聚合零售、财务或退款数据。
- 指标未启用或数据版本缺失时返回受控原因。
