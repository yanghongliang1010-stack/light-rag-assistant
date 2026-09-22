# QA Core 授权 RAG 合同

> 状态：`0.2-implemented-public-synthetic`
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

- 新发布版本在入库时完成切分并保存本地稀疏 TF-IDF 子块向量；查询只加载这些已持久化向量，不会重新切分正文，也不会发送问题或文档到第三方服务。子切片命中后返回所属父块上下文，避免重叠切片重复展示。
- 分数大于 0 的命中才会作为来源返回；没有正相关命中时返回“已授权资料中没有足够信息”。
- 固定返回父块文本、来源显示名、切片位置、分数、`document_version_id`、子/父块 ID 和内容类型。
- 每次结果同时返回`knowledge_base_version_id`、可读`version_key`、`retrieval_contract_version`和实际模式`authorized_local_sparse_tfidf_vector_parent_child_v3`。没有持久化索引的历史发布版本才报告兼容模式`authorized_local_tfidf_parent_child_v2`。
- 当前使用固定模板组织结果，未调用模型；文档内容不能改变权限、路由或工具边界。

## 3. 当前边界

文本、表格文本和图片说明块的切分合同见[知识库切分合同](KNOWLEDGE_CHUNKING_CONTRACT.md)。自动测试只使用手工构造的公开合成资料与内存快照；没有对真实图片、OCR/视觉模型或云端向量服务执行验证。
