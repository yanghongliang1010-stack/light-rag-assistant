# QA Core 第一版数据字典

## 文档状态

- 版本：`0.1-confirmed`
- 确认日期：2026-08-23
- 当前数据版本：`dataco_v1`
- 当前导入模式：`HISTORICAL_FULL`
- 适用范围：DataCo 订单明细、商品主表和字段说明；其他三个来源不进入第一版主线
- 当前证据：已核对处理版表头、行列数、空值、主外键和既有指标口径；尚未设计数据库表或实现系统导入

## 1. 字典的使用方式

本字典回答六个问题：当前有什么数据、每行代表什么、哪个字段是键、逻辑类型是什么、哪些字段必须存在、哪些业务事实仍然缺失。

字段的“规范名”是 QA Core 后续代码和数据库设计的逻辑名称，不表示数据库字段已经建立。来源列仍保留中文原名，阶段 3 设计数据库时必须从本字典映射，不能重新猜测含义。

### 1.1 必填级别

| 级别 | 含义 | 缺失时行为 |
|---|---|---|
| 核心必填 | 标识、时间、状态或第一版黄金问题所需事实 | 当前批次不得发布 |
| 能力必填 | 只有启用对应商品、折扣、配送、客户分群或地区分析时才必须提供 | 禁用对应能力；若批次声明支持该能力则不得发布 |
| 可选 | 冗余、展示或暂不进入第一版指标的来源字段 | 允许为空，但不得用其他字段猜测填充 |
| 受限 | 可以本机聚合，但不得默认展示、写入普通日志或发送云端 | 违反安全边界时不得发布或对外返回 |

### 1.2 逻辑类型

- `string/id`：即使来源看起来是数字，也按字符串标识保存，不做加减、不去前导零。
- `integer`：整数数量或天数。
- `decimal/money`：使用十进制定点语义，计算前不转二进制浮点，不先逐行四舍五入。
- `decimal/ratio`：来源比例，仅按已确认语义使用。
- `datetime/local-unknown-tz`：格式为`YYYY-MM-DD HH:MM`，来源时区未知，不平移为`Asia/Shanghai`。
- `enum/string`：保留来源原值，并通过版本化允许列表校验；未知值不自动归类。
- `boolean`：来源的 0/1 标志，仍需保留来源语义和版本。

## 2. 数据对象、粒度和关联

| 对象 | 当前文件 | 粒度 | 主键 | 关联/时间 | 当前规模 |
|---|---|---|---|---|---:|
| `order_detail` | `dataco_order_detail_v1.csv` | 一行一个订单明细 | `order_detail_id` ← `订单明细ID` | `product_id`关联商品；`ordered_at`形成业务日期 | 180,519 行 / 45 列 |
| `order` | 从订单明细逻辑聚合 | 一个订单可有多条明细 | `order_id` ← `订单ID` | 订单数必须去重，不得按明细行数计算 | 65,752 个订单 |
| `product` | `dataco_product_master_v1.csv` | 一个商品一条当前主数据 | `product_id` ← `商品编号` | 与全部订单明细 100% 关联 | 118 行 / 6 列 |
| `business_date` | 从订单明细派生 | 下单时间的来源自然日 | `DATE(ordered_at)` | DataCo 只做历史按日模拟 | 1,127 个日期 |
| `field_metadata` | `dataco_field_dictionary_v1.csv` | 一个来源字段一条说明 | 来源英文字段 | 只作元数据，不作业务事实 | 53 行 / 3 列 |

约束：

1. 金额、数量和利润从唯一`order_detail_id`粒度聚合；`order_id`重复出现通常是一单多明细，不得据此去重。
2. `product_id`是唯一商品身份；商品名称、分类、售价和状态只是属性。
3. 当前`session_mode=NO_SESSION`，不生成`live_session_id`。
4. 订单内嵌商品属性用于历史来源对照；当前商品展示优先关联商品主表。未来如需历史属性版本，必须补充生效时间，不能用当前主表覆盖历史事实。

## 3. 订单明细 45 列映射

以下 45 列与私有处理版表头一一对应。`当前空值`只描述`dataco_v1`快照，不代替未来必填合同。

| 编号 | QA Core 规范名 | DataCo 来源列 | 逻辑类型 | 必填级别 | 当前空值 | 用途与边界 |
|---|---|---|---|---|---:|---|
| OD-01 | `payment_method` | `支付方式` | `enum/string` | 能力必填 | 0 | 支付方式聚合；不得解释为支付成功事实 |
| OD-02 | `actual_shipping_days` | `实际发货天数` | `integer` | 能力必填 | 0 | 配送分析来源值 |
| OD-03 | `scheduled_shipping_days` | `计划配送天数` | `integer` | 能力必填 | 0 | 配送计划来源值 |
| OD-04 | `recorded_profit_amount_alias` | `单笔订单利润` | `decimal/money` | 可选 | 0 | 与`订单利润`当前 100% 一致；仅作对账，不重复累计 |
| OD-05 | `source_customer_sales_amount` | `客户累计消费额` | `decimal/money` | 可选、受限 | 0 | 缺少统计时点和生成口径，不进入正式销售额 |
| OD-06 | `delivery_status` | `配送状态` | `enum/string` | 能力必填 | 0 | 配送状态分析；分母口径确认后才可作为正式延迟率 |
| OD-07 | `source_late_delivery_risk` | `延迟发货风险` | `boolean` | 可选 | 0 | 来源风险标志；与天数复算有 4,423 行不一致，不能当作推导真值 |
| OD-08 | `source_category_id` | `分类ID` | `string/id` | 可选 | 0 | 来源分类标识；不代替稳定商品编号 |
| OD-09 | `source_category_name` | `商品分类` | `string` | 能力必填 | 0 | 订单发生时的来源分类属性，用于对照 |
| OD-10 | `customer_city` | `客户城市` | `string` | 可选、受限 | 0 | 只允许足够粒度的地区聚合，不返回客户明细组合 |
| OD-11 | `customer_country` | `客户国家` | `string` | 可选、受限 | 0 | 地区聚合 |
| OD-12 | `pseudonymous_customer_id` | `客户ID` | `string/id` | 可选、受限 | 0 | 数据集内部假名化关联；不默认展示或记录日志 |
| OD-13 | `customer_segment` | `客户类型` | `enum/string` | 可选、受限 | 0 | 客户分群聚合，不作个人画像决策 |
| OD-14 | `customer_state` | `客户州/省` | `string` | 可选、受限 | 0 | 地区聚合 |
| OD-15 | `source_department_id` | `部门ID` | `string/id` | 可选 | 0 | 来源部门标识 |
| OD-16 | `source_department_name` | `部门名称` | `string` | 能力必填 | 0 | 部门维度分析 |
| OD-17 | `market_region` | `市场区域` | `enum/string` | 能力必填 | 0 | 市场区域聚合 |
| OD-18 | `shipping_city` | `收货城市` | `string` | 可选、受限 | 0 | 只允许地区聚合，不显示订单级地址组合 |
| OD-19 | `shipping_country` | `收货国家` | `string` | 能力必填 | 0 | 收货国家聚合 |
| OD-20 | `pseudonymous_order_customer_id` | `订单客户ID` | `string/id` | 可选、受限 | 0 | 订单—客户内部关联；不默认展示或记录日志 |
| OD-21 | `ordered_at` | `下单时间` | `datetime/local-unknown-tz` | 核心必填 | 0 | 形成业务日期；当前 180,519/180,519 按分钟格式解析成功 |
| OD-22 | `order_id` | `订单ID` | `string/id` | 核心必填、受限 | 0 | 订单粒度去重和安全待办查询；普通日志不记录真实值 |
| OD-23 | `source_product_barcode_id` | `商品条码ID` | `string/id` | 可选 | 0 | 来源条码标识，不作为 QA Core 商品主键 |
| OD-24 | `discount_amount` | `明细折扣额` | `decimal/money` | 能力必填 | 0 | 记录折扣额；与原价销售额对账 |
| OD-25 | `source_discount_rate` | `明细折扣率` | `decimal/ratio` | 可选 | 0 | 只作来源参考；仅 94.44% 能反算折扣额，不用于反推金额 |
| OD-26 | `order_detail_id` | `订单明细ID` | `string/id` | 核心必填、唯一 | 0 | 事实主键和导入幂等键；当前 180,519 个全部唯一 |
| OD-27 | `original_unit_price` | `商品单价(原价)` | `decimal/money` | 能力必填 | 0 | 记录原价单价；与数量复算原价销售额 |
| OD-28 | `source_profit_ratio` | `明细利润率` | `decimal/ratio` | 可选 | 0 | 只作来源参考；仅 63.97% 能反算利润，不直接平均或反推 |
| OD-29 | `item_quantity` | `购买数量` | `integer` | 核心必填 | 0 | 第一版销量事实；仅正式状态进入销量 |
| OD-30 | `gross_sales_amount` | `销售额` | `decimal/money` | 能力必填 | 0 | 原价销售额事实；当前与原价单价乘数量 100% 一致 |
| OD-31 | `recorded_sales_amount` | `明细总额` | `decimal/money` | 核心必填 | 0 | 第一版正式销售额来源；是折扣后记录金额，不声称平台结算额 |
| OD-32 | `recorded_profit_amount` | `订单利润` | `decimal/money` | 核心必填 | 0 | 第一版记录利润来源；不等于已审计毛利 |
| OD-33 | `shipping_region` | `收货大区` | `enum/string` | 能力必填 | 0 | 收货大区聚合 |
| OD-34 | `shipping_state` | `收货州/省` | `string` | 可选、受限 | 0 | 地区聚合 |
| OD-35 | `order_status` | `订单状态` | `enum/string` | 核心必填 | 0 | 只有`已完成`、`已关闭`进入正式销售指标；未知状态隔离或排除并告警 |
| OD-36 | `product_id` | `商品编号` | `string/id` | 核心必填、外键 | 0 | 稳定商品键；必须关联商品主表 |
| OD-37 | `source_product_category_id` | `商品分类ID` | `string/id` | 可选 | 0 | 来源商品分类标识；与分类字段并存供对账 |
| OD-38 | `source_product_description` | `商品描述` | `string` | 可选 | 180,519 | 当前全空，不生成描述、不进入 RAG |
| OD-39 | `source_product_image_url` | `商品图片链接` | `string/url` | 可选 | 0 | 仅作来源属性；未验证链接长期有效性，不自动联网抓取 |
| OD-40 | `source_product_name` | `商品名称(原文)` | `string` | 可选 | 0 | 来源原文名称，当前用于本地对照，不进入公开演示 |
| OD-41 | `source_product_price` | `商品售价` | `decimal/money` | 可选 | 0 | 与订单原价单价当前 100% 一致；不重复累计 |
| OD-42 | `source_product_status` | `商品状态` | `enum/string` | 可选 | 0 | 来源状态快照，不代表实时库存数量 |
| OD-43 | `shipped_at` | `发货时间` | `datetime/local-unknown-tz` | 能力必填 | 0 | 配送时间分析；源时区未知 |
| OD-44 | `shipping_mode` | `配送方式` | `enum/string` | 能力必填 | 0 | 配送方式聚合 |
| OD-45 | `source_product_name_zh` | `商品名称(中文)` | `string` | 能力必填 | 0 | 当前与商品主表按编号核对一致；身份仍以`product_id`为准 |

## 4. 商品主表 6 列映射

| 编号 | QA Core 规范名 | DataCo 来源列 | 逻辑类型 | 必填级别 | 当前空值 | 用途与边界 |
|---|---|---|---|---|---:|---|
| PM-01 | `product_id` | `商品编号` | `string/id` | 核心必填、唯一 | 0 | 商品主键；118 个非空唯一编号 |
| PM-02 | `product_name` | `商品名称(中文)` | `string` | 核心必填 | 0 | 当前商品展示名称；名称变化不能改变商品身份 |
| PM-03 | `category_name` | `商品分类` | `string` | 能力必填 | 0 | 商品分类展示和聚合 |
| PM-04 | `listed_price` | `商品售价` | `decimal/money` | 能力必填 | 0 | 当前展示价格；无生效时间，不能证明任意历史时点售价 |
| PM-05 | `product_status` | `商品状态` | `enum/string` | 能力必填 | 0 | 当前来源状态；不能替代`available_stock`或实时在售事实 |
| PM-06 | `department_name` | `所属部门` | `string` | 能力必填 | 0 | 部门维度展示和聚合 |

商品主表是当前属性展示的优先来源，但没有`effective_from/effective_to`，因此它只是静态快照，不是商品属性历史表。

## 5. 派生字段和批次元数据

这些字段不直接来自 DataCo CSV。它们是已确认的逻辑派生或导入追溯字段，不表示数据库已经实现。

| 规范名 | 类型 | 来源/公式 | 必填 | 用途与边界 |
|---|---|---|---|---|
| `business_date` | `date` | `DATE(ordered_at)` | 核心必填 | DataCo 按来源本地自然日解释，不声称真实业务时区 |
| `is_formal_sales_status` | `boolean` | `order_status IN ('已完成','已关闭')` | 核心必填 | 控制正式销售额、销量和记录利润范围 |
| `batch_id` | `string/id` | 导入批次 | 核心必填 | 追踪同一导入任务 |
| `source_system` | `string/id` | 来源登记 | 核心必填 | 隔离不同业务命名空间 |
| `schema_version` | `string/id` | 字段映射合同 | 核心必填 | 当前建议标识为`dataco-v1-processed`，最终名称在架构阶段固化 |
| `data_version` | `string/id` | 成功发布的候选版本 | 核心必填 | 回答、导出和回归必须可追溯 |
| `source_exported_at` | `datetime`或缺失 | 来源批次清单 | 条件必填 | 当前 DataCo 无法确认，必须显示缺失，不能用接收时间冒充 |
| `received_at` | `datetime` | 本机接收记录 | 核心必填 | 审计接收时间，不代表业务数据新鲜度 |
| `session_mode` | `enum/string` | 当前固定`NO_SESSION` | 核心必填 | 禁止伪造直播场次 |

完整批次字段、指纹、游标和原子发布规则见`DATA_IMPORT_CONTRACT.md`。

## 6. 来源优先级与禁止混用

| 业务含义 | 第一版事实来源 | 不得替代为 |
|---|---|---|
| 商品身份 | 商品主表与订单共同验证的`商品编号` | 商品名称、分类、条码、图片链接 |
| 订单明细身份 | `订单明细ID` | `订单ID`或`订单ID + 商品编号` |
| 正式销售额 | 正式状态下`SUM(明细总额)` | `客户累计消费额`、商品售价、利润或比例字段 |
| 原价销售额 | 正式状态下`SUM(销售额)` | 商品主表售价直接相加 |
| 销量 | 正式状态下`SUM(购买数量)` | 明细行数或去重订单数 |
| 记录利润 | 正式状态下`SUM(订单利润)` | 平均`明细利润率`或倒推成本 |
| 商品当前展示属性 | 商品主表 | 订单内嵌属性静默覆盖主表 |
| 配送风险 | 来源`配送状态`和`延迟发货风险`分别保留 | 将二者不一致的 4,423 行静默改成同一结果 |
| 库存 | 当前无来源 | `商品状态`、销量或商品主表行数 |
| 退款 | 当前无来源 | `已取消`、负数量或负利润 |

## 7. 当前明确缺失的业务事实

| 缺失对象 | 未来最小字段 | 当前影响 | 当前系统行为 |
|---|---|---|---|
| 库存快照 | `snapshot_at/product_id/available_stock/locked_stock/in_transit_stock` | 无法回答当前或历史库存 | 返回`MISSING_INVENTORY_SNAPSHOT`，不从商品状态推断数量 |
| 退款事实 | `refund_id/order_id/refund_status/refund_amount/refund_completed_at` | 无法计算净销售额、退款率和退款金额占比 | 返回`MISSING_REFUND_FACTS`，不把取消当退款 |
| 成本事实 | `order_detail_id/product_id/cost_amount/cost_effective_at` | 无法计算正式毛利和毛利率 | 只允许展示“记录利润”，不倒推成本 |
| 分润结算 | `settlement_id/order_detail_id/share_amount/settlement_status/settled_at/rule_version` | 无法计算已结算分润 | 拒答，不按猜测比例反算 |
| 售后记录 | `after_sale_id/order_id/product_id/reason_code/reason_text/status/occurred_at` | 无法分析售后原因和未处理售后 | 拒答；自由文本必须先检查个人信息 |
| 售后规则文档 | `document_id/source/version/effective_from/content/cloud_permission` | Q017 无授权证据来源 | 返回`MISSING_AUTHORIZED_AFTERSALES_RULES` |
| 直播场次 | `source_system/source_session_id/live_session_id/started_at/ended_at/timezone`及订单关联键 | 无法做真实场次级分析 | 返回`MISSING_LIVE_SESSION_DATA`，只允许历史按日模拟 |
| 订单状态历史 | `order_detail_id/status/changed_at` | 无法还原状态变化时间线 | 只能查询当前静态快照 |
| 部分取消事实 | `order_detail_id/cancelled_quantity/cancelled_at` | 无法计算部分取消 | 不猜测数量或时间 |
| 每日增量元数据 | `source_updated_at`、连续游标、删除事件，或完整日期快照声明 | 当前无法安全增量 | 只允许`HISTORICAL_FULL` |
| 真实时区和实时水位 | 来源时区、导出时间、数据截止时间 | 无法声称“现在”或“实时” | 显示历史样本和数据截止边界 |

## 8. 已删除、禁止重新引入的字段

DataCo 处理版已删除以下 9 列：`客户邮箱`、`客户名`、`客户姓`、`客户密码(脱敏)`、`客户街道`、`客户邮编`、`纬度`、`经度`、`收货邮编`。

- 这些列不属于第一版业务必需字段，不得从原始文件重新复制到应用数据库、测试、日志、截图或公开样例。
- 未来确有业务理由时，需要重新说明用途、最小字段、保留期限和访问范围，并得到项目负责人明确确认。
- 当前保留的假名化客户 ID 和地区字段仍是受限数据，不能因为删除了姓名和地址就视为公开数据。

## 9. DataCo v1 导入校验门禁

1. `dataco_order_detail_v1.csv`必须是 45 列，`dataco_product_master_v1.csv`必须是 6 列；字段映射与本字典一致。
2. `order_detail_id`、`order_id`、`product_id`、`ordered_at`、`order_status`、`item_quantity`、`recorded_sales_amount`和`recorded_profit_amount`非空且类型可解析。
3. 订单明细`order_detail_id`唯一，商品主表`product_id`唯一，订单`product_id`全部关联主表。
4. `ordered_at`和`shipped_at`必须按`YYYY-MM-DD HH:MM`解析；DataCo 不做时区平移。
5. 金额关系按既有 0.02 容差核对；比例字段不反推金额。
6. 未知订单状态不自动并入正式销售；商品状态不解释为库存数量。
7. `source_product_description`当前允许全空，但不得生成虚假描述或进入 RAG。
8. 任一硬门禁失败时，候选批次不得发布；不静默删除或修正异常行。

## 10. 当前真实性边界

- 本字典证明的是：`dataco_v1`当前处理版的字段、粒度、逻辑类型、必填级别、来源映射和缺失事实已经统一记录。
- 类型是 QA Core 的逻辑合同，不是已经建立的数据库列类型；最终 SQL 类型、索引和约束属于阶段 3 的 ERD 设计。
- 当前没有应用导入、数据库、API、Web、RAG 索引或每日增量运行证据。
- DataCo 仍是来源与许可证无法追溯、仅限本机学习的一次性历史样本，不能表述为真实店铺生产数据。
