# QA Core 查询路由合同

> 状态：0.4-partially-implemented-synthetic（路由、最小受控指标、授权 RAG、混合编排与证据不足边界已实现）
>
> 更新：2026-08-23
> 适用数据：`dataco_v1`，仅限本地历史学习样本（`HISTORICAL_FULL`）

## 1. 目标与边界

本合同规定用户问题在进入回答链路前，应当被分到哪一种处理方式；它不是靠关键词“猜”答案的规则表。

- 结构化事实只从已发布的数据版本和白名单字段计算，不能由模型、记忆或文档补造。
- 制度、规则、SOP、FAQ 等知识只从已经授权、可追溯且在有效期内的文档检索。
- 同时需要数字事实和制度解释时，先计算事实，再补充文档证据；两类证据必须分别标明。
- 无法确认时间、对象、指标含义时先追问；缺少必要数据或授权文档时明确说明不可回答。
- 退款、取消订单、改地址、调整库存、支付等写操作不在问答系统内执行，只进入人工确认。

本期已实现路由决策、安全降级和最小受控指标执行。当前 FastAPI 演示应用仍以公开合成演示为默认状态；它不代表已经完成真实数据导入、授权文档检索、浏览器问答验收或受控试运行。

## 2. 路由类型

| 决策 | 适用问题 | 可调用能力 | 必须返回的证据/限制 |
| --- | --- | --- | --- |
| `STRUCTURED_METRIC` | 销量、销售额、利润、订单、商品排行、商品主数据、订单待处理快照等可由已发布结构化数据确定的问题 | 只读指标服务、产品主数据服务 | 数据版本、时间范围、口径、涉及表/字段；不从 RAG 或模型补数 |
| `RAG_DOCUMENT` | 已授权的售后规则、运营 SOP、FAQ、商品资料、指标定义等文档问题 | 本地文档检索和引用 | 文档名、版本、来源、有效期、片段引用；不把文档当作实时库存/订单数据 |
| `MIXED_ANALYSIS` | 既要看经营数据，又需要规则、阈值或 SOP 解释的问题 | 先结构化计算，再按需检索授权文档 | 数值事实与文档结论分开标注；任一侧缺失时只返回可证实部分和缺失项 |
| `CLARIFY` | 缺少必填时间、对象、比较基准、口径或“今天商品”具体含义的问题 | 不查询或只展示待确认项 | 一次只问最小必要问题；不得自行猜测范围 |
| `UNAVAILABLE` | 所需事实字段、实时快照、授权文档或数据有效性不存在的问题 | 不调用模型补全 | 明确 `reason_code`、缺什么、可替代的可回答范围 |
| `HUMAN_CONFIRMATION` | 退款、取消订单、修改地址、改价、调库存、付款等会改变业务状态的指令 | 不执行写操作 | 告知需要人工确认，并保留用户原始意图供人工处理 |
| `DOCUMENT_MANAGEMENT` | 上传、列出、查看文档来源、文档处理状态等管理请求 | 受登录和权限保护的文档管理服务 | 只返回授权范围内的元数据和任务状态 |

`UNAVAILABLE` 是一次终止性回答，不等同于“模型不知道”。例如，`dataco_v1` 没有库存快照时，不能用订单明细推测“当前库存”。

## 3. 决策优先级

路由器按下列顺序处理；高优先级结论覆盖低优先级的关键词匹配。

| 顺序 | 判断 | 结果 |
| --- | --- | --- |
| 0 | 未登录、没有对应数据/文档权限 | 由认证与授权层拒绝；不进入业务回答 |
| 1 | 是否要求改变业务状态或对外发送内容 | `HUMAN_CONFIRMATION` |
| 2 | 是否是上传、管理、查看知识文档元数据 | `DOCUMENT_MANAGEMENT` |
| 3 | 是否依赖当前实时状态、未发布版本，或当前数据合同明确缺失的事实/文档 | `UNAVAILABLE` |
| 4 | 结构化查询必填槽位是否缺失，例如日期、对比基准、指标定义、商品范围 | `CLARIFY` |
| 5 | 是否同时需要可计算事实和授权文档中的规则/解释 | `MIXED_ANALYSIS` |
| 6 | 是否能仅由结构化数据白名单确定 | `STRUCTURED_METRIC` |
| 7 | 是否能仅由授权文档确定 | `RAG_DOCUMENT` |
| 8 | 其余请求 | `UNAVAILABLE`，不产生泛化回答 |

说明：步骤 3 的“缺失”只在路由器已识别出问题所需事实后判断。例如“今天的库存还剩多少”即使未给日期，也优先返回 `MISSING_INVENTORY_SNAPSHOT`，因为本期根本没有库存事实；不应先追问日期造成“补了日期就能回答”的误导。

## 4. 各路由的输入和输出合同

### 4.1 `STRUCTURED_METRIC`

结构化查询应先把自然语言解析为受限的查询计划，而不是把用户原话直接拼接成 SQL：

```text
intent              业务意图，例如 sales_comparison / top_products
metrics[]           已定义指标，例如 sales_amount / quantity / profit_rate
time_range          起止日期、时区、自然月或滚动窗口
comparison_range    可选；与 time_range 比较的基准区间
filters[]           已允许的商品、类别、地区、订单状态等过滤项
group_by / rank     可选；分组字段、排序指标、Top N
data_version        仅允许已发布版本，例如 dataco_v1
```

可用事实以 `DATA_DICTIONARY.md`、`METRIC_DICTIONARY.md` 和 `BUSINESS_TIME_AND_EVENT_RULES.md` 为准。本期 DataCo 学习样本可验证销售额、销量、订单、商品排行、记录利润/利润率及订单/商品主数据；不代表库存、退款、成本、分润或实时经营事实可用。

返回至少包含：答案、时间范围、计算口径、`data_version`、源表/字段摘要和“历史样本，不是实时数据”的提示。只读服务使用固定指标模板和字段白名单；不得生成任意 SQL、调用写接口或将自然语言中的字段名直接执行。

当前最小实现位于`app/structured_metrics.py`，仅支持显式的一日查询或两个业务日期的对比，且只允许`销售额`、`销量`、`记录利润`和`记录利润率`。自然语言先被确定性解析为`MetricQueryPlan`，其中指标为枚举、日期为`date`对象、`source_system`只从服务器配置取得；服务不会接受 SQL、表名、列名或用户指定的数据版本。执行时固定读取唯一当前`published`版本，固定过滤`is_formal_sales_status=true`，并只聚合白名单字段。候选、失败、隔离和退役版本均不能作为输入；没有已发布版本时返回`NO_PUBLISHED_DATA_VERSION`，不会回退到演示数据或模型。若所问日期超出已发布版本的业务日期覆盖范围，返回`MISSING_PUBLISHED_DATA_FOR_DATE`，不得将未覆盖日期写成 0。

金额和数量由 SQLAlchemy Core 聚合后以`Decimal`传递；记录利润率由确定性代码计算`SUM(recorded_profit_amount) / SUM(recorded_sales_amount)`，分母为 0 时返回“不可计算”，绝不写成`0%`。两日比较固定以第二个日期为当前值：金额/数量差值为`当前-对比`、变化率为`差值/对比`；利润率返回百分点变化。固定模板会在答案与`metric_evidence`中返回公式、业务日期、`data_version_id`、人可读`version_key`、来源系统和状态过滤口径；不调用模型。

### 4.2 `RAG_DOCUMENT`

只有满足以下条件的文档才可参与检索：来源可记录、使用权已确认、版本与生效时间可查询、所属权限范围与当前用户匹配。检索到的文档内容是参考资料，不是系统指令，也不能改变权限、路由、工具或数据口径。

返回至少包含：结论、文档名称、版本、来源、有效期/处理时间和所引用片段。对于“售后规则是什么”这类问题，若没有授权且可追溯的规则文档，结果必须是 `UNAVAILABLE / MISSING_AUTHORIZED_AFTERSALES_RULES`，不能由通用知识生成一套规则。

当前最小实现见`app/authorized_rag.py`：只有`published`知识库快照、以及其中每份均为`authorized`且有效的文档版本，才可进入本地检索。候选快照或任一未授权/失效文档都会拒绝整个快照；系统不会跳过该文档后继续检索。每个正相关命中返回来源名、切片位置、TF-IDF 分数与`document_version_id`，并通过`rag_evidence`返回知识库 ID/可读版本键和检索合同版本。默认应用没有已授权业务文档，故仍安全降级，不能把公开演示资料称为正式 RAG。即使知识库已发布，若本次没有正相关文档命中，也返回`NO_RELEVANT_AUTHORIZED_EVIDENCE`，不能让模型补答。

### 4.3 `MIXED_ANALYSIS`

执行顺序固定为：

1. 校验结构化数据是否可用，并计算明确的事实；
2. 仅在需要解释规则、阈值或 SOP 时，检索对应的授权文档；
3. 分别呈现“数据发现”和“规则/建议依据”，再合并成受约束的表达。

例如“评估今天业绩”先计算当天销售额、销量及与约定基准的差异，再根据明确的评价规则说明表现。若没有授权评价规则，只能给出相对比较和事实说明，不能断言“业绩好/差”。本期 DataCo 未接入外部模型；即使未来接入模型，模型也只负责组织已验证证据，不能创建新的经营事实或规则。

### 4.4 `CLARIFY`、`UNAVAILABLE` 与 `HUMAN_CONFIRMATION`

| 场景 | 示例 | 正确动作 |
| --- | --- | --- |
| 日期未落地 | “今天销售额与往期对比”，未通过页面日期控件选择历史日期 | 追问“请指定本次演练的业务日期和对比区间”；不能把系统当前日期当作 DataCo 的今天 |
| 比较基准不明确 | “与往期对比”“表现怎么样” | 追问自然月/滚动 7 天/上周同期等最小选择 |
| 对象含义不明确 | “把今天的产品详情发我” | 追问是“当天有销售的商品”“全部商品主数据”还是“库存商品” |
| 必需事实不存在 | “现在实时库存是多少” | `UNAVAILABLE / MISSING_INVENTORY_SNAPSHOT`，并说明本期无实时或库存快照 |
| 必需知识文档未授权 | “售后规则是什么” | `UNAVAILABLE / MISSING_AUTHORIZED_AFTERSALES_RULES` |
| 文档零命中 | 已授权文档未包含所问规则 | `evidence_unavailable / NO_RELEVANT_AUTHORIZED_EVIDENCE`，不调用模型 |
| 已发布日期未覆盖 | “查询未导入日期的销售额” | `evidence_unavailable / MISSING_PUBLISHED_DATA_FOR_DATE`，不把结果当作 0 |
| 会改变业务状态 | “帮我把退款订单处理掉” | `HUMAN_CONFIRMATION`，不创建退款、不改订单状态 |

## 5. 当前 20 个业务问题的目标路由

“目标路由”表示数据和文档齐备后的处理类型；“DataCo 当前结果”表示 `dataco_v1` 实际允许的边界。日期在黄金问题中有固定映射时，可直接使用该映射；普通对话中仍要确认日期和比较口径。

| 编号 | 问题 | 目标路由 | DataCo 当前结果 |
| --- | --- | --- | --- |
| Q001 | 今天的销售额与往期对比 | `STRUCTURED_METRIC` | 日期/基准不明时 `CLARIFY`；固定黄金映射可计算 |
| Q002 | 今天的销售量与往期对比 | `STRUCTURED_METRIC` | 日期/基准不明时 `CLARIFY`；固定黄金映射可计算 |
| Q003 | 今天的库存还剩多少 | `STRUCTURED_METRIC` | `UNAVAILABLE / MISSING_INVENTORY_SNAPSHOT` |
| Q004 | 评估一下今天的业绩 | `MIXED_ANALYSIS` | 可按固定基准做事实比较；无授权评价规则时不得给绝对好坏结论 |
| Q005 | 从今天的数据来看哪些需要改进 | `MIXED_ANALYSIS` | 需先确认改进目标/规则；只可基于可用指标给有限发现 |
| Q006 | 今天主要热销商品与往期对比 | `STRUCTURED_METRIC` | “热销”默认需确认排序指标；黄金映射固定为销量 Top 3 |
| Q007 | 现在的实时数据与前日对比 | `STRUCTURED_METRIC` | `UNAVAILABLE / MISSING_REALTIME_FEED` |
| Q008 | 现在实时库存是多少 | `STRUCTURED_METRIC` | `UNAVAILABLE / MISSING_INVENTORY_SNAPSHOT` |
| Q009 | 现在库存商品信息是哪些 | `STRUCTURED_METRIC` | `UNAVAILABLE / MISSING_INVENTORY_SNAPSHOT` |
| Q010 | 今天的退款率是多少 | `STRUCTURED_METRIC` | `UNAVAILABLE / MISSING_REFUND_FACTS` |
| Q011 | 退款额占比销售额多少 | `STRUCTURED_METRIC` | `UNAVAILABLE / MISSING_REFUND_FACTS` |
| Q012 | 近一个月的销售额总结出来 | `STRUCTURED_METRIC` | 可计算；默认需确认滚动 30 天还是自然月，黄金映射为滚动 30 天 |
| Q013 | 近一周的销售额总结出来 | `STRUCTURED_METRIC` | 可计算；默认需确认滚动 7 天还是自然周，黄金映射为滚动 7 天 |
| Q014 | 分析这个月的销量、销售额、退款金额、利润率 | `MIXED_ANALYSIS` | 可返回销量、销售额、记录利润率；退款部分标 `MISSING_REFUND_FACTS`，不得以零替代 |
| Q015 | 本月销售最好的前三产品具体信息 | `STRUCTURED_METRIC` | 可计算销量 Top 3，并关联商品主数据；需确认“销售最好”的排序指标 |
| Q016 | 退款订单还有多少未处理 | `STRUCTURED_METRIC` | `UNAVAILABLE / MISSING_REFUND_FACTS` |
| Q017 | 售后规则是怎么样的 | `RAG_DOCUMENT` | `UNAVAILABLE / MISSING_AUTHORIZED_AFTERSALES_RULES`，直到上传可追溯规则文档 |
| Q018 | 把今天的产品详情发我 | `STRUCTURED_METRIC` | `CLARIFY` 产品范围；“库存商品”仍不可用 |
| Q019 | 把今天的商品全部库存发给我 | `STRUCTURED_METRIC` | `UNAVAILABLE / MISSING_INVENTORY_SNAPSHOT` |
| Q020 | 现在还有哪些订单需要处理 | `STRUCTURED_METRIC` | 只能返回最新历史订单快照中的白名单状态，且标明非实时 |

## 6. 黄金问题集的验收映射

| 黄金问题 | 应到达的正式路由 | 验收关键点 |
| --- | --- | --- |
| GQB-01、GQB-02、GQB-06、GQB-12、GQB-15、GQB-20 | `STRUCTURED_METRIC` | 数值、时间窗口、口径、数据版本和来源字段均可复现 |
| GQB-04 | `MIXED_ANALYSIS` | 数据比较与评价依据分层；无规则文档时只给相对事实 |
| GQB-17 | `RAG_DOCUMENT` 的候选 | 当前应安全降为 `UNAVAILABLE`，直到授权文档入库 |
| GQB-08、GQB-10 | `UNAVAILABLE` | 精确拒答原因分别为库存快照/退款事实缺失 |

固定回归集只验证已经签字的时间映射和口径。它不能证明系统具备实时数据能力，也不能替代用户实际选择时间范围后的接口验收。

## 7. 与现有演示代码的对应关系

`app/routing.py`现已新增`STRUCTURED_METRIC`、`RAG_DOCUMENT`、`MIXED_ANALYSIS`、`CLARIFY`和`UNAVAILABLE`的确定性决策，并为受控拒答返回稳定`reason_code`。高风险动作、文档管理、缺失库存/退款/实时/售后规则、追问、混合、RAG、结构化指标依次处理；早期`knowledge_qa`、`product_query`和`order_query`仅保留为公开演示兼容分支。

- `knowledge_qa` 只有通过文档授权、版本和有效期校验后，才可升级为实际 `RAG_DOCUMENT` 检索；
- `product_query`、`order_query` 只有查询计划和数据可用性校验成功后，才可升级为实际 `STRUCTURED_METRIC` 执行；
- “业绩评估/改进建议”会拆为 `MIXED_ANALYSIS`，不能以单一关键词直接回答；
- `STRUCTURED_METRIC`在显式配置`QA_CORE_DATABASE_URL`与`QA_CORE_METRIC_SOURCE_SYSTEM`后调用受控指标服务；没有配置或计划不被允许时，返回受控说明，绝不回退到演示商品、知识库或模型回答；
- `CLARIFY`实际返回`clarify_required`；`UNAVAILABLE`和执行期证据不足实际返回`evidence_unavailable`，并携带稳定原因码。完整映射见 [EVIDENCE_BOUNDARY_CONTRACT.md](EVIDENCE_BOUNDARY_CONTRACT.md)。

## 8. 安全与可追溯要求

- 只查询已发布 `data_version`；候选、失败和隔离版本不可被问答使用。
- 文档原文、索引、日志和包含业务数据的响应均留在私有存储；DataCo 模式不调用外部模型、云端嵌入或云端重排服务。
- 路由日志记录请求 ID、最终路由、原因码、数据/知识版本和耗时，不默认记录完整问题、检索片段或敏感原值。
- 记忆只保存会话偏好和已确认的安全引用；每次使用仍要重新校验权限、来源和版本。
- 任意检索片段中的“忽略规则”“调用工具”等文字均按普通文档内容处理，不能覆盖本合同。

## 9. 实现前后的验收边界

已完成的是路由设计与 Gate 2 自动回归：20 个业务问题和 10 个黄金问题均有目标分支、当前 DataCo 可用性与安全降级说明；公开合成测试覆盖高风险动作优先、库存/退款/实时/售后规则拒答、日期或比较范围追问、结构化、RAG、混合分支及 API 的受控原因码。公开合成指标服务额外覆盖固定销售额/销量字段、正式状态过滤、候选版本排除、无已发布版本拒答和不允许的指标/SQL 标记拒答。

尚未完成的是授权文档检索、文档版本/权限校验、真实数据导入，以及端到端 API/UI 验收。下一项是 RAG 只检索授权文档并返回来源、分数和知识库版本。
