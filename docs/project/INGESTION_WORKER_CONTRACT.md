# 导入 Worker 处理合同

> 状态：`0.1-implemented-synthetic`（公开合成 CSV 自动验证通过；未处理真实数据）

## 1. 当前支持范围

当前 Worker 只处理`qa-core-public-example-v1`的公开合成 CSV 批次，且一批必须包含：

- `PRODUCT_MASTER`：商品编号、名称、分类、展示价格、状态、部门；
- `ORDER_DETAIL`：订单明细编号、订单编号、来源本地下单时间、商品编号、数量、原价、销售额、折扣、记录销售额、记录利润和订单状态。

CSV 必须是 UTF-8（可带 BOM）、表头精确匹配合同、文件 SHA-256 必须与`import_file`登记值一致。XLSX 可以在接收层登记，但当前 Worker 会受控拒绝；不把“可上传”误写为“已解析”。

## 2. Worker 顺序

1. 仅通过`task_id`领取`pending`任务，读取数据库登记的私有文件引用；不接受客户端路径或文件内容。
2. 验证文件位置、指纹、CSV 编码、表头、数量/金额/时间类型、商品关联和订单明细唯一性；每个完成步骤写入固定顺序的 Checkpoint。
3. 拒绝姓名、手机号、地址、支付账号和订单备注等禁止字段；不记录行内容或私有路径。
4. 把商品身份、商品快照和订单明细写入同一个不可查询的`data_version(candidate)`事务。
5. 将任务推进至`indexing`，并记录当前批次没有授权文档，因此本地索引为“不适用”。
6. 在同一数据库事务内退役同来源的旧正式数据版本、发布候选`data_version`并将任务改为`completed`；结构化批次没有授权文档时不创建空的`knowledge_base_version`。事务提交后才执行缓存登记的最佳努力清理。

已实现的 Checkpoint 为`MANIFEST_LOCKED`（接收事务内）、`INPUTS_VERIFIED`、`SCHEMA_AND_KEYS_VALIDATED`、`CANDIDATE_VERSION_ALLOCATED`、`PRODUCT_SNAPSHOT_STAGED`、`ORDER_FACTS_STAGED`、`RECONCILIATION_PASSED`、`INDEX_REQUIREMENT_DECIDED`和`INDEX_VERIFIED_OR_NA`。每条摘要只包含文件/商品/订单明细行数、总字节数、候选版本 ID 或索引枚举结果；不保存原始行、文件正文、私有路径、密钥或自由文本错误。

## 3. 失败分类与有限重试

不支持的 schema、缺少文件、指纹不一致、非 CSV、编码/表头不匹配、敏感字段、空必填字段、金额关系不成立、重复商品/订单明细或未知商品都是永久数据/合同错误：当前任务直接进入`failed`，不创建新尝试。Worker 随后将仍在私有`incoming/`的输入移入私有`quarantine/`，把`import_file.storage_state`标记为`quarantined`，并为任务生成至多一条受控错误报告。报告只含受控错误分类、中文说明和下一步建议，不含原始文件名、路径、数据行或堆栈。

当前只将私有文件读取或指纹读取的`OSError`、以及受控`ConnectionError`/`TimeoutError`归为短暂基础设施错误。Worker 会先把当前任务标记为`failed`，再创建同批次的新`pending`任务；旧任务绝不回跳。此类短暂错误不会隔离文件，也不会生成永久错误报告。数据库约束确保一批最多 3 次尝试、任一时刻只有 1 条活跃任务。Celery 只投递新`task_id`并等待 10 秒，不启用`autoretry`；若 broker 投递失败，新尝试保持`pending`，不会创建更多任务。数据库本身不可用而无法保存失败或新尝试时，不猜测重试结果，等待后续受控恢复。

## 4. 验证与限制

合成测试验证了 3 个商品和 5 条订单明细在当前 9 个 Checkpoint 都通过后，由`indexing`原子进入`completed`，候选版本变为唯一当前`published`版本；旧正式版本会先退役。缓存清理在提交后执行，清理接口失败不会回滚已发布数据。敏感列和重复订单明细均被拒绝且不写入候选事实。还验证了永久敏感字段错误不创建新尝试、两份合成输入会移入隔离区并形成不泄漏原始字段/路径的报告；临时存储读取失败则保留输入、不生成该报告，依序创建第 2、3 次尝试并在第 3 次失败后停止。

尚未连接 Pilot PostgreSQL、Redis 或实际 Celery Worker，未读取真实 CSV，也未解析 XLSX、建立真实知识索引或发布真实数据版本。任务进度页面已有独立 Gate 2 回归，但未与真实导入流程在浏览器中验证。公开合成`completed`不代表真实黄金问题、真实业务数据或受控试运行通过。
