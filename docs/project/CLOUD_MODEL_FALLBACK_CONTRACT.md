# QA Core 云端模型降级合同

> 状态：`implemented-synthetic-verified`
>
> 适用范围：阶段 7 的混合分析路由；仅适用于模型组织层已经获得结构化事实和授权 RAG 证据之后。

## 触发条件

当已明确批准的外部模型运行模式为`EXTERNAL_MODEL_APPROVED`，但一次 Chat Completions 请求发生传输失败、返回结构不符合合同或返回空内容时，模型组织器只返回受控码`EXTERNAL_MODEL_UNAVAILABLE`。不得把提供商地址、异常正文、密钥或业务上下文带给用户、日志或降级原因。

模型调用不做跨提供商重试；更不会改发到未经批准的云端模型。配置缺失仍属于`MODEL_NOT_CONFIGURED`，本机回环模型故障属于`LOCAL_MODEL_UNAVAILABLE`，两者不被伪装为云端服务故障。

## 固定降级结果

混合链路已先后成功取得下列本地、可追溯证据时，外部模型失败会返回：

1. `answer_mode=mixed_local_evidence_fallback`；
2. `degraded_reason=EXTERNAL_MODEL_UNAVAILABLE_FALLBACK_LOCAL_EVIDENCE`；
3. 原始受控结构化结果及其数据版本、公式、日期；
4. 已授权文档的本地检索结果及其来源、知识库/检索版本；
5. 明确提示“云端模型暂时不可用”，且不生成额外经营结论或建议。

此降级不是从 Memory、旧演示资料或缓存猜测事实。结构化证据或授权 RAG 证据未取得时，模型不会开始，仍按`EVIDENCE_BOUNDARY_CONTRACT.md`追问或拒答。

## 验证边界

自动测试使用公开合成结构化数据、公开合成 SOP 与网络替身，验证外部模型失败只发起一次模拟请求，并回退至已取得的本地证据。没有配置密钥、没有连接真实外部模型、没有发送真实业务数据，也不代表真实云端可用性或费用已验证。
