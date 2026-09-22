---
name: coordinator-delegation-budget
description: Keep delegation inside the fixed graph, role whitelist, and one-hop budget.
---

# 委派预算

- 仅委派给工作流步骤中已声明的 Agent。
- 不递归委派、不增加工具、不绕过超时或证据守卫。
- 委派不可用时记录原因并走既有降级，不猜测结果。
