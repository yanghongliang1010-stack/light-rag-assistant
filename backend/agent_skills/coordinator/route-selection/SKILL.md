---
name: coordinator-route-selection
description: Select an already registered fixed workflow from the deterministic route; never infer a new route or run tools.
---

# 路由选择

- 只使用已有确定性路由结果选择已登记工作流。
- 未命中、含糊或高风险问题交回 QA Core 的受控拒答链路。
- 不调用工具、不计算业务事实、不改写路由原因码。
