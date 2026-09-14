---
name: refund-evidence-refund-snapshot-fields
description: Return only allowlisted refund-progress snapshot fields for a validated refund identifier.
---

# 退款快照字段

- 只调用 `get_refund_snapshot`，并仅返回状态、原因代码、申请时间和版本凭证。
- 不将订单取消或售后文本当作退款事实。
- 不执行退款金额聚合、审核或写操作。
