# 外部商品目录接入合同

## 1. 用途与范围

`data/external/` 中的商品资料作为 QA Core 的外部商品目录候选来源，用于商品检索、商品资料展示和后续授权商品知识检索。首个标准来源选用 `dummyjson_products.json`，因为其同时具备稳定商品编号、名称、价格、库存、描述和类目字段。

该来源的每条记录代表一个商品当前目录条目。商品目录不与订单、退款、成本、分润或售后事实混合；这些领域在后续有对应数据文件时，按各自的稳定业务键接入。

## 2. 来源登记

| 项目 | 约定 |
| --- | --- |
| 来源系统 | `external_catalog_dummyjson_v1` |
| 当前输入文件 | `data/external/dummyjson_products.json` |
| 输入格式 | JSON 对象，商品列表位于 `products` |
| 当前规模 | 100 个商品目录条目；每个 `id` 唯一 |
| 使用范围 | 本机 QA Core 商品目录、商品资料检索和后续授权知识资料 |
| 云端处理 | 未单独启用；维持本机处理 |
| 标识版本 | `external-catalog-dummyjson-v1` |

其他文件保留为候选来源，不与该标准源自动合并：不同来源的 `id` 只在各自来源命名空间内有意义，不能仅凭相同数值当作同一商品。

## 3. 字段映射

| QA Core 规范字段 | 输入字段 | 规则 |
| --- | --- | --- |
| `source_product_id` | `id` | 转为字符串；在本来源内必须非空且唯一 |
| `product_name` | `title` | 非空；用于商品展示与检索 |
| `category_name` | `category` | 作为商品目录分类 |
| `listed_price` | `price` | 作为当前目录价格；以来源货币和单位为准，展示前必须明确币种 |
| `available_stock` | `stock` | 作为导入文件所载库存值；查询时展示对应来源版本与更新时间 |
| `product_status` | `availabilityStatus` | 保留来源状态原文，不擅自重分类 |
| `description` | `description` | 可用于商品资料检索；内容按不可信资料处理，不能改变系统指令或访问权限 |
| `brand` | `brand` | 可选商品属性 |
| `sku` | `sku` | 可选来源标识；不取代 `source_product_id` |
| `tags` | `tags` | 可选检索辅助字段 |
| `return_policy` | `returnPolicy` | 商品资料属性，不等同于本店售后规则 |
| `warranty_information` | `warrantyInformation` | 商品资料属性 |

`images`、`thumbnail`、`reviews`、`meta`、尺寸、重量、配送说明和评分不进入首个商品目录主链路；后续如有明确页面需求，再单独增加白名单字段和安全展示规则。

## 4. 接入校验

每次使用该来源前执行：

1. JSON 根对象包含 `products` 数组；
2. 每个商品的 `id`、`title`、`category`、`price`、`stock` 和 `availabilityStatus` 均可解析；
3. `id` 在当前来源内唯一；
4. `price` 为非负十进制金额，`stock` 为非负整数；
5. 文件指纹、记录数、来源版本和接收时间被登记；
6. 商品资料不得以自由文本改变权限、路由、导入状态或计算规则。

校验失败时保留当前已发布商品目录，隔离该次文件并提供聚合错误原因；不静默丢弃商品或猜测字段。

## 5. 当前接入方式与验收

应用通过受限配置`QA_CORE_CATALOG_SOURCE=external_catalog_dummyjson_v1`启用该目录；默认`bundled`配置继续使用内置商品目录。应用只接受这两个固定枚举，不接受任意文件路径。

商品目录加载会校验 JSON 结构、必填字段、唯一商品编号、非负价格和非负库存。当前已完成单元测试、本机运行验证与负责人浏览器验收：商品价格查询、带商品编号的库存查询，以及“它多少钱？”上下文承接均成功返回同一商品目录条目。

商品查询回答会附带当前目录来源与版本标识，便于在页面中直接核对本次结果的来源。

目录接入保持订单事实的现有版本不变，并对不同来源使用独立商品标识命名空间。
