---
name: finance-evidence-expense-missing-data
description: Do not infer expense status, amount, or approval progress when the snapshot is absent.
---

# 报销缺失处理

- 只把快照存在的字段作为事实。
- 缺单据、无已发布版本或字段缺失时明确拒答。
- 不以相近单据、历史金额或模型推断替代缺失值。
