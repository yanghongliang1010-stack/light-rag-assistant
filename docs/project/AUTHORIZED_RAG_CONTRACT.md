# QA Core 授权 RAG 合同

> 状态：`0.1-implemented-public-synthetic`
>
> 适用范围：阶段 7 的本地只读授权 RAG；外部模型、云端 Embedding 与 Rerank 均不在本合同范围内。

## 1. 准入条件

只有`PublishedKnowledgeBase`可以被`AuthorizedRagService`检索，并且必须同时满足：

- `visibility_state=published`；候选、失败、隔离或退役快照一律拒绝。
- 知识库有不可为空的 ID、可读版本键和检索合同版本。
- 每份`AuthorizedDocument`都有文档版本 ID、来源显示名和非空正文。
- 每份文档都必须是`authorization_state=authorized`且`effective=true`。

任一文档不满足条件时，整个快照以`MISSING_AUTHORIZED_DOCUMENTS`拒绝，而不是跳过未授权文档后继续检索。没有配置授权知识库时，聊天路由维持`routing_only`降级，绝不回退到公开演示`DocumentStore`或模型回答。

## 2. 检索与回答

- 仅使用本地 TF-IDF，对已授权快照中的切片检索；不会发送问题或文档到第三方服务。
- 分数大于 0 的命中才会作为来源返回；没有正相关命中时返回“已授权资料中没有足够信息”。
- 固定返回文本摘录、来源显示名、切片位置、分数和`document_version_id`。
- 每次结果同时返回`knowledge_base_version_id`、可读`version_key`、`retrieval_contract_version`和实际模式`authorized_local_tfidf`。
- 当前使用固定模板组织结果，未调用模型；文档内容不能改变权限、路由或工具边界。

## 3. 当前边界

自动测试只使用手工构造的公开合成 SOP/FAQ 文本和内存快照。项目默认运行环境仍没有真实已授权售后规则或 SOP，也没有真实`knowledge_base_version`、文档持久化、索引发布、权限数据库或浏览器问答验证。因此不能表述为已经接入真实业务 RAG。
