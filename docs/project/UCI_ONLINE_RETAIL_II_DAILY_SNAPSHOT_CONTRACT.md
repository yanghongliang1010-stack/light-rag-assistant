# UCI Online Retail II 每日快照接入合同

## 来源与用途

- 来源：UCI Machine Learning Repository，Online Retail II。
- 许可证：CC BY 4.0。
- 用途：QA Core 单负责人零售运营问答与按日导入试运行。
- 本地处理：源工作簿和处理结果均存放于仓库外私有数据目录；不调用外部模型。

## 每日快照模式

- 批次类型：`DAILY_PARTITION_SNAPSHOT`。
- 来源系统：`uci_online_retail_ii`。
- 时区：`Europe/London`；币种：`GBP`。
- 业务日期：一个批次只覆盖一个完整自然日，`complete_snapshot=true`。
- 订单取消：保留为`已关闭`状态，不计入正式销售统计。

## 文件与字段

每个业务日生成：

1. `product_master.csv`：商品编号、名称、分类、标价、状态、部门。
2. `order_detail.csv`：订单明细编号、订单编号、商品编号、下单时间、状态、数量、单价、销售金额、折扣、入账金额与记录利润。
3. `batch_manifest.json`：批次元数据、行数和 SHA-256 指纹。

商品编号使用来源 `StockCode`；订单明细编号由工作表标识和来源行号组成。来源中的客户标识不进入任何处理后的 CSV 或批次清单。

## 处理与验证

处理脚本：`scripts/prepare_uci_daily_snapshots.py`。

脚本读取私有 `.xlsx` 文件，生成前 10 个连续业务日的私有 CSV 文件包；输出前执行源表头检查，并拒绝缺少商品、订单、时间、数量或价格的记录。导入服务需进一步校验：声明日期与订单日期一致、商品引用完整、明细编号唯一、金额关系正确，以及新快照只替换其声明日期分区。
