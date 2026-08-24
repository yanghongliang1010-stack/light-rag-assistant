# QA Core 证据不足与数据不完整合同

> 状态：`implemented-synthetic-gate-2`
>
> 适用范围：阶段 7 的结构化、授权 RAG、混合分析和路由边界。

## 1. 两种结果

系统只在缺少**可由用户补充的查询条件**时追问；缺少业务事实、已发布版本或授权文档时直接拒答。两者都不得改用模型、Memory、公开演示资料或常识补全。

| 情况 | `answer_mode` | 示例 | 行为 |
| --- | --- | --- | --- |
| 条件不完整 | `clarify_required` | 未给业务日期、比较基准或对象范围 | 一次提示最小必要补充项，不执行查询 |
| 证据不可用 | `evidence_unavailable` | 没有库存快照、退款事实、已发布数据或相关授权文档 | 说明缺什么、原因码和可行下一步，不生成答案 |

`degraded_reason`固定返回稳定原因码；用户提示不回显 SQL、私有路径、原始行、密钥或异常堆栈。

## 2. 结构化数据边界

- 没有当前`published`数据版本：`NO_PUBLISHED_DATA_VERSION`。
- 查询日期在已发布版本的`data_date_start/data_date_end`范围外：`MISSING_PUBLISHED_DATA_FOR_DATE`，拒绝把它当作 0。
- 有真实业务记录但销售额为 0 时，仍可返回“比例不可计算”；这与“日期未被数据覆盖”不同。
- 日期格式或范围本身不足：`DATE_SCOPE_NOT_SUPPORTED`，只追问日期，不查询数据库。
- 不在指标白名单内的指标或存在危险查询标记：拒答`METRIC_NOT_ALLOWLISTED`或`UNSAFE_QUERY_TEXT`。

## 3. 授权文档与混合分析边界

- 没有已授权文档快照：`MISSING_AUTHORIZED_DOCUMENTS`。
- 已授权文档存在但没有正相关命中：`NO_RELEVANT_AUTHORIZED_EVIDENCE`；返回知识库版本凭证，但不输出无来源结论。
- 混合分析必须同时具备结构化事实与至少一条授权文档命中。任一侧失败或文档零命中时停止，模型不会被调用。

## 4. 已知固定拒答

库存、退款、实时和缺授权售后规则分别返回`MISSING_INVENTORY_SNAPSHOT`、`MISSING_REFUND_FACTS`、`MISSING_REALTIME_FEED`和`MISSING_AUTHORIZED_AFTERSALES_RULES`。这些是当前数据合同明确的缺失事实，不是模型能力问题。

## 5. 验证边界

本合同由公开合成 SQLite、内存知识库和模型替身回归验证。没有读取真实数据、启动本地/外部模型、执行 TCP/API 或浏览器流程；因此当前仅为 Gate 2 自动验证。
