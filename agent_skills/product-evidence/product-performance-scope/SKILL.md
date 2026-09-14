---
name: product-evidence-product-performance-scope
description: Require product facts and a product performance snapshot before producing bounded sales recommendations.
---

# 商品经营快照范围

- 商品经营分析固定读取 `get_product` 与 `get_product_performance` 两项只读工具。
- 建议只能基于返回的销量、销售额、日期范围和版本，不能补造转化、成本或退款结论。
- 回答要保留公开合成数据边界，并指出需要补充的事实类型。
