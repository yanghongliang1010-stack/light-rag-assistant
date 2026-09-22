# 授权知识库切分合同

> 状态：`implemented-public-synthetic`（2026-09-21）

## 支持范围

- 文本切分：按句子优先的本地切分。知识库发布页可用滑杆或精确数字输入设置父块大小（200–4,000）、子块大小（80–1,000）和子块衔接（0 至子块大小减 1）；推荐初值为 800 / 160 / 24 字符。
- 父子切分：发布事务先生成父块和子块，并为全部子块计算、持久化本地稀疏 TF-IDF 向量；查询只读取已保存的子块向量，命中后返回其所属父块。相同父块只返回一次，避免重叠子块重复展示。
- 多模态内容块：`text`、`table`、`image` 三种类型均可纳入同一文档版本；表格须提供已规范化文本，图片须提供已授权说明和受控素材引用。

`content_blocks_json`持久化内容块的类型、标题、文本和受控素材引用；`knowledge_base_version.chunking_config_json`持久化本次发布的切分配置。`knowledge_parent_chunk`、`knowledge_child_chunk`和`knowledge_vector_index`在同一发布事务中持久化父块、子块及 TF-IDF 稀疏向量统计。每个版本都使用其发布时的配置，新设置不会改变已发布版本。新发布版本的检索合同为`retrieval-local-sparse-tfidf-vector-parent-child-v3`，来源响应包含`child_chunk_id`、`parent_chunk_id`和`content_kind`。没有持久索引的历史版本才会按旧路径兼容读取。

## 内容去重

- 发布前与发布事务都会对规范化内容块计算本地 MD5；它只用于精确内容去重，不是安全、授权或文件完整性凭证。
- 同一次提交中存在相同内容，或内容已存于知识库时，资料会被拒绝，且不会进入父子切分、向量索引或新版本发布。
- `POST /api/v1/knowledge-bases/duplicates`只返回本次提交中命中的资料名称，不返回 MD5、既有资料名称、正文或检索片段；前端会在提交前显示“上传文件或内容已经存在”。

## 安全边界

- 不接收图片二进制、外部 URL 或本机绝对路径；`asset_ref`只是内部稳定引用。
- 不包含 OCR、视觉模型、图像向量化、稠密语义 Embedding 或云端向量库；这里的“向量”仅指保存在受控数据库内的本地 TF-IDF 稀疏权重。原始媒体、文档正文和问题均不外发。
- 图片说明和表格文本应在发布前完成授权、必要脱敏与人工核对；切分不改变授权、生效期、版本或发布门禁。

## API 输入

`POST /api/v1/knowledge-bases`的每份资料可继续提供旧版`text`，或改为提供`content_blocks`，两者必须且只能选择一种。请求可带`chunking_config`；服务端拒绝子块大于父块、衔接大于等于子块或超出界限的配置。图片块示例：

```json
{
  "kind": "image",
  "title": "冷链标签",
  "text": "蓝色标签表示冷链商品，需要使用保温箱发货。",
  "asset_ref": "media-public-synthetic-cold-chain-v1"
}
```

此合同只经公开合成单元、数据库和 API 回归验证；未对真实媒体、OCR/视觉模型、浏览器发布界面或 Pilot PostgreSQL 执行验证。
