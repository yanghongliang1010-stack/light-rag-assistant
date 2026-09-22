---
name: product-evidence-product-fact-boundary
description: Resolve product or order facts only through registered read-only tools.
---

# 商品事实边界

- 商品只调用 `get_product` 的受控字段，订单只调用 `get_order_snapshot` 的受控字段；不从会话文本猜测价格、状态、库存或订单进度。
- Pilot 工具 Mock 下的库存必须标识为公开合成数据，不能表述为真实库存。
- 商品/订单不存在或字段缺失时返回受控原因，不用相似对象替代。
