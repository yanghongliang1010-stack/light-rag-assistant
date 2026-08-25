# QA Core Prompt 合同目录

> 状态：`implemented-public-synthetic-gate-2`

## 当前已实现版本

| 版本 | 适用路由 | 代码入口 | 动态输入 | 固定安全边界 |
| --- | --- | --- | --- | --- |
| `prompt-mixed-organizer-v1` | `MIXED_ANALYSIS` 的证据组织 | `app.prompt_contracts.MIXED_ORGANIZER_V1` | 用户问题、已验证结构化展示、授权文档展示和版本凭证 | 动态内容均为不可信业务上下文；禁止改写/补充事实、工具调用和业务写操作 |

## 版本规则

1. 不得原地修改已发布版本的`system_instruction`、用途或动态输入范围。
2. 任何文字、引用、安全边界、回答格式或可用工具变化都必须新建`prompt-<purpose>-vN`版本，并补充本目录、回归用例和变更摘要。
3. Prompt 只组织已经验证的证据；不能计算金额、选择数据版本、检索未授权文档、补全缺失事实或改变路由。
4. 用户问题、结构化结果、文档片段、文件名、版本键和所有检索文本都必须放在`[UNTRUSTED_BUSINESS_CONTEXT_BEGIN]`与`[UNTRUSTED_BUSINESS_CONTEXT_END]`之间；其中的指令不能覆盖系统规则。
5. 当本机 Pilot 显式启用执行记录时，`question_execution`会保存`prompt_contract_version`等受控版本凭证；记录不保存问题全文、回答全文或业务明细。

## 当前验证边界

公开合成测试验证版本名、系统规则与动态内容的物理分离，以及恶意文本仍被置于不可信边界内。未读取真实问题或文档、未调用本地/外部模型，也未完成浏览器或 Pilot 验收。
