# QA Core DataCo v1 处理证据

## 执行结果

2026-08-22，项目负责人明确授权使用本机 Python 标准库生成脱敏 CSV。处理在仓库外的私有数据区离线完成，没有调用网络、模型或第三方服务。

正式处理版位于私有目录 `processed/dataco_v1/`：

| 文件 | 行数 | 列数 | 结果 |
|---|---:|---:|---|
| `dataco_order_detail_v1.csv` | 180,519 | 45 | 通过 |
| `dataco_product_master_v1.csv` | 118 | 6 | 通过 |
| `dataco_field_dictionary_v1.csv` | 53 | 3 | 通过 |

订单处理版只删除已批准的 9 个字段，没有删除记录、去重、修正异常或更改其他业务值。转换清单为私有目录中的 `processed/dataco_v1/manifest_v1.json`。

## 执行方式

生成命令：

```text
python3 /Users/yanghongliang/Documents/Codex/PrivateData/qa-core/exports/build_dataco_processed_v1.py
```

独立复扫命令：

```text
python3 /Users/yanghongliang/Documents/Codex/PrivateData/qa-core/exports/validate_dataco_processed_v1.py
```

聚合验证结果保存在私有目录 `exports/dataco_processed_validation_v1.json`。脚本与报告都不输出原始行。

## 验证结果

以下检查全部通过：

- 原始文件 SHA-256 与首轮数据质量基线一致，原文件未发生变化。
- 三个输出行数分别为 180,519、118、53。
- 三个输出列数分别为 45、6、3。
- 没有行宽错误和重复表头。
- 9 个禁止字段全部不存在。
- 保留字段的值与记录顺序和原始文件投影完全一致。
- 订单明细 ID 无空值，180,519 个全部唯一。
- 订单包含 118 个商品编号，商品主表包含同样的 118 个编号；缺失和未使用编号均为 0，覆盖率 100%。
- 三个 CSV 与转换清单权限均为 `0600`，只允许当前本机用户读写。

## 当前证据边界

本证据仅证明 DataCo v1 私有处理版已经在本机生成并通过数据级复扫。它不代表 QA Core 已实现数据上传/导入 API、数据库入库、Web 登录、问答、部署或受控试运行。
