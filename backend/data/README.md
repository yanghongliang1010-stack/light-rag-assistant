# QA Core 仓库内公开数据清单

> 最近核对：2026-09-15。此目录不承载真实业务数据、生产备份、密钥或 Pilot 私有数据库。

## 分类与允许用途

| 位置 | 类型 | 允许用途 | 禁止用途 |
| --- | --- | --- | --- |
| `examples/` | 手工构造的公开合成夹具与清单 | 自动测试、导入合同、Mock Tool、文档演示 | 推断真实经营结果、用户或 SLA |
| `products.json`、`orders.json`、`ecommerce_faq.txt`、`rag_intro.txt` | 公开本地演示夹具 | 8010 兼容演示与受控回归 | Pilot 真实业务结论、用户画像或外部模型输入 |
| `external/dummyjson_products.json` | 第三方 DummyJSON 公开样例快照 | 外部商品目录适配与离线测试 | 作为管理员、客户或真实店铺数据；不得上传到 Pilot 业务库 |

`external/dummyjson_products.json`包含 DummyJSON 样例中的虚构 reviewer 名称和 email-like 字段。它们不是本项目用户数据，也不应用作问答、日志、截图或外发样本；任何新测试应优先使用`examples/`中的最小合成夹具。

## 验收规则

1. 所有 JSON 必须可用 UTF-8 解析；所有 TXT 必须可用 UTF-8 读取。
2. 新增公开数据必须注明来源、是否合成、是否含个人字段以及可使用范围。
3. 真实数据只能位于仓库外的私有数据区，不能复制、抽样或脱敏后提交到此目录。
4. 自动测试不得读取私有数据目录，也不得把本目录内容自动发送给外部模型。

公开最小夹具的字段、固定计算值和限制见 [examples/README.md](examples/README.md)。
