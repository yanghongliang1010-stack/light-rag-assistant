# =============================================================================
# QA Core 模块说明：backend/tests/test_knowledge_chunking.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""文本、父子和多模态说明块的本地授权检索回归。"""

from __future__ import annotations

import unittest

from app.authorized_rag import AuthorizedDocument, AuthorizedRagService, PublishedKnowledgeBase
from app.knowledge_chunking import (
    CHILD_CHUNK_SIZE,
    ChunkingConfig,
    KnowledgeChunkingError,
    KnowledgeContentBlock,
    chunk_document,
    normalize_chunking_config,
    normalize_content_blocks,
)


class KnowledgeChunkingTests(unittest.TestCase):
    def test_text_is_split_into_retrievable_children_with_parent_context(self) -> None:
        text = "开头背景。" + "普通说明。" * 180 + "唯一检索词：满额包邮规则。" + "收尾说明。" * 180
        parents, children = chunk_document(
            document_version_id="doc-text-v1",
            content_blocks=(KnowledgeContentBlock(kind="text", text=text),),
        )

        self.assertGreater(len(parents), 1)
        self.assertGreater(len(children), len(parents))
        self.assertTrue(all(len(child.text) <= CHILD_CHUNK_SIZE for child in children))
        self.assertTrue(
            all(child.parent_chunk_id.startswith("doc-text-v1:b1:p") for child in children)
        )

    def test_retrieval_uses_child_match_and_returns_its_parent_only_once(self) -> None:
        text = "开头背景。" + "普通说明。" * 35 + "唯一检索词：满额包邮规则。" + "收尾说明。" * 35
        service = _service(
            AuthorizedDocument(
                document_version_id="doc-parent-child-v1",
                source_name="public-policy.txt",
                text=text,
            )
        )

        result = service.search("满额包邮规则", top_k=3)

        self.assertEqual(len(result.sources), 1)
        source = result.sources[0]
        self.assertIn("开头背景", source.text)
        self.assertIn("收尾说明", source.text)
        self.assertLess(len(source.matched_text or ""), len(source.text))
        self.assertIsNotNone(source.child_chunk_id)
        self.assertIsNotNone(source.parent_chunk_id)
        self.assertEqual(
            result.evidence.retrieval_mode, "authorized_local_bm25_tfidf_rrf_parent_child_v4"
        )

    def test_table_and_image_descriptions_are_chunked_and_retrievable_locally(self) -> None:
        service = _service(
            AuthorizedDocument(
                document_version_id="doc-multimodal-v1",
                source_name="public-operation-material-v1",
                text="",
                content_blocks=(
                    KnowledgeContentBlock(
                        kind="table",
                        title="发货时效表",
                        text="商品类型 | 最晚发货时间\n普通商品 | 48 小时",
                    ),
                    KnowledgeContentBlock(
                        kind="image",
                        title="仓库标签照片",
                        text="蓝色标签表示冷链商品，需要使用保温箱发货。",
                        asset_ref="media-public-synthetic-cold-chain-v1",
                    ),
                ),
            )
        )

        table = service.search("普通商品最晚多久发货")
        image = service.search("冷链商品如何发货")

        self.assertEqual(table.sources[0].content_kind, "table")
        self.assertIn("表格：", table.sources[0].text)
        self.assertEqual(image.sources[0].content_kind, "image")
        self.assertIn("图片说明：", image.sources[0].text)
        self.assertIn("未调用模型", image.text)

    def test_image_block_requires_an_authorized_asset_reference(self) -> None:
        with self.assertRaisesRegex(KnowledgeChunkingError, "IMAGE_ASSET_REF_REQUIRED"):
            normalize_content_blocks(
                content_blocks=(KnowledgeContentBlock(kind="image", text="没有受控引用的图片说明"),)
            )

    def test_child_chunks_never_exceed_their_configured_size_after_overlap(self) -> None:
        _, children = chunk_document(
            document_version_id="doc-overlap-v1",
            content_blocks=(
                KnowledgeContentBlock(kind="text", text="短句。" * 52 + "没有标点的长文本" * 42),
            ),
        )

        self.assertTrue(all(len(child.text) <= CHILD_CHUNK_SIZE for child in children))

    def test_custom_parent_child_sizes_and_overlap_are_applied(self) -> None:
        config = ChunkingConfig(parent_chunk_size=240, child_chunk_size=100, child_chunk_overlap=30)
        parents, children = chunk_document(
            document_version_id="doc-custom-config-v1",
            content_blocks=(KnowledgeContentBlock(kind="text", text="分段内容。" * 220),),
            chunking_config=config,
        )

        self.assertGreater(len(parents), 1)
        self.assertTrue(all(len(parent.text) <= 240 for parent in parents))
        self.assertTrue(all(len(child.text) <= 100 for child in children))

    def test_invalid_parent_child_configuration_is_rejected(self) -> None:
        with self.assertRaisesRegex(KnowledgeChunkingError, "CHILD_CHUNK_EXCEEDS_PARENT"):
            normalize_chunking_config(
                ChunkingConfig(parent_chunk_size=200, child_chunk_size=300, child_chunk_overlap=0)
            )
        with self.assertRaisesRegex(KnowledgeChunkingError, "OVERLAP_INVALID"):
            normalize_chunking_config(
                ChunkingConfig(parent_chunk_size=800, child_chunk_size=160, child_chunk_overlap=160)
            )


def _service(document: AuthorizedDocument) -> AuthorizedRagService:
    return AuthorizedRagService(
        PublishedKnowledgeBase(
            knowledge_base_version_id="kb-parent-child-v1",
            version_key="kb-public-parent-child-v1",
            retrieval_contract_version="retrieval-local-tfidf-parent-child-v2",
            visibility_state="published",
            documents=(document,),
        )
    )


if __name__ == "__main__":
    unittest.main()
