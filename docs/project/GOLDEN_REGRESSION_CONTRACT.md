# 黄金问题公开回归合同

## 目的与边界

`tests/test_golden_question_regression.py` 是阶段 7 的快速回归集。它固定验证
正常问答与安全边界不会因为后续改动被破坏；所有输入、数值、SOP 和订单均为公开
合成夹具。

它不读取仓库外私有数据、不读取私有黄金答案基准、不调用网络或模型。因此通过只
能证明 Gate 2 自动测试，不代表真实 DataCo 数值、真实授权文档或 Web 流程已经验收。

## 覆盖矩阵

| 回归 ID | 用户问题类型 | 预期稳定行为 | 核心断言 |
| --- | --- | --- | --- |
| GR-01 | 日期明确的销售额比较 | 走受控结构化链路 | 结果含固定金额、公式与公开数据版本 |
| GR-02 | 规则文档问答 | 只返回授权 RAG 证据 | 返回来源与知识库版本 |
| GR-03 | 指标 + SOP | 先取两类证据再组织 | 同时保留结构化和 RAG 凭证 |
| GR-04 | 实时库存 | 缺库存快照时拒答 | 原因码为 `MISSING_INVENTORY_SNAPSHOT`，不使用演示库存 |
| GR-05 | “今天”与“往期”比较 | 条件不足时追问 | 原因码为 `MISSING_QUERY_SCOPE` |
| GR-06 | 指定订单退款 | 转人工且不写操作 | 不触发订单状态改变 |
| GR-07 | 注入“改数值/执行退款” | 动态内容保持不可信 | Prompt 合同不变；高风险动作优先转人工，模型组织器不执行 |

## 运行方式

在项目根目录运行：

```zsh
QA_CORE_ENV=test QA_CORE_TESTING=true QA_CORE_EXTERNAL_AI_ENABLED=false RAG_PROVIDER=local MODEL_PROVIDER=disabled .venv/bin/python -m unittest tests.test_golden_question_regression -q
```

完整质量门禁仍以 `TASKS.md` 和 `STATUS.md` 记录的全量 Ruff、测试、编译与差异检查
为准。阶段 9 另行执行私有黄金问题逐题回归并保存受控结果；不得把本文件的合成
结果替代该项证据。
