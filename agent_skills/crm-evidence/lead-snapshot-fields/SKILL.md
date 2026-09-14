---
name: crm-evidence-lead-snapshot-fields
description: Return only allowlisted lead and opportunity snapshot fields for a validated lead identifier.
---

# 商机快照字段

- 只调用 `get_lead_snapshot`，编号必须匹配受控格式。
- 仅返回工具白名单中的阶段、来源、区域、金额和版本凭证。
- 不执行模糊匹配、联系人查询或写回操作。
