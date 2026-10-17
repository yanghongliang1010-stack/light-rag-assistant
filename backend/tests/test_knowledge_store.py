# =============================================================================
# QA Core 模块说明：backend/tests/test_knowledge_store.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""持久化授权知识库的公开合成回归。"""

from __future__ import annotations

import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from app import (
    execution_records,  # noqa: F401
    import_models,  # noqa: F401
)
from app.auth_bootstrap import metadata
from app.authorized_rag import AuthorizedRagError
from app.import_models import (
    knowledge_base_version,
    knowledge_child_chunk,
    knowledge_document_version,
    knowledge_parent_chunk,
    knowledge_vector_index,
)
from app.knowledge_chunking import ChunkingConfig, KnowledgeContentBlock
from app.knowledge_store import (
    DatabaseAuthorizedRagService,
    KnowledgeBasePublisher,
    KnowledgeDocumentInput,
    KnowledgeStoreError,
)
from sqlalchemy import create_engine, select


class KnowledgeStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.engine = create_engine(f"sqlite:///{Path(self.directory.name) / 'knowledge.sqlite3'}")
        metadata.create_all(self.engine)
        self.publisher = KnowledgeBasePublisher(self.engine)

    def tearDown(self) -> None:
        self.engine.dispose()
        self.directory.cleanup()

    def test_publishes_authorized_documents_and_rag_loads_current_version(self) -> None:
        publication = self.publisher.publish(
            version_key="kb-policy-v1",
            documents=(
                KnowledgeDocumentInput(
                    source_name="after-sales-policy-v1",
                    document_kind="POLICY",
                    text="签收后七天内可以申请退货。",
                    authorization_scope_ref="policy-local-use-v1",
                ),
            ),
            now=datetime(2026, 8, 25, tzinfo=UTC),
        )

        result = DatabaseAuthorizedRagService(self.engine).search("七天内能退货吗")

        self.assertEqual(publication.document_count, 1)
        self.assertEqual(result.evidence.knowledge_base_version_key, "kb-policy-v1")
        self.assertEqual(result.sources[0].source, "after-sales-policy-v1")
        self.assertIn("七天内", result.text)

    def test_new_publication_retires_previous_knowledge_base(self) -> None:
        now = datetime(2026, 8, 25, tzinfo=UTC)
        self.publisher.publish(
            version_key="kb-policy-v1",
            documents=(self._document("旧规则：付款后四十八小时内发货。"),),
            now=now,
        )
        self.publisher.publish(
            version_key="kb-policy-v2",
            documents=(self._document("新规则：付款后二十四小时内发货。"),),
            now=now + timedelta(minutes=1),
        )

        result = DatabaseAuthorizedRagService(self.engine).search("多久发货")
        with self.engine.connect() as connection:
            published = (
                connection.execute(
                    select(knowledge_base_version.c.version_key).where(
                        knowledge_base_version.c.visibility_state == "published",
                        knowledge_base_version.c.retired_at.is_(None),
                    )
                )
                .scalars()
                .all()
            )

        self.assertEqual(published, ["kb-policy-v2"])
        self.assertEqual(result.evidence.knowledge_base_version_key, "kb-policy-v2")
        self.assertIn("二十四小时", result.text)

    def test_list_versions_returns_only_safe_registration_metadata(self) -> None:
        self.publisher.publish(
            version_key="kb-policy-v1",
            documents=(self._document("签收后七天内可以申请退货。"),),
            now=datetime(2026, 8, 25, tzinfo=UTC),
        )

        versions = self.publisher.list_versions()

        self.assertEqual(versions[0].version_key, "kb-policy-v1")
        self.assertEqual(versions[0].documents[0].source_name, "delivery-policy-v1")
        self.assertEqual(versions[0].documents[0].document_kind, "POLICY")
        self.assertFalse(hasattr(versions[0].documents[0], "text"))

    def test_rejects_duplicated_or_expired_documents_before_publication(self) -> None:
        with self.assertRaisesRegex(KnowledgeStoreError, "SOURCE_DUPLICATED"):
            self.publisher.publish(
                version_key="kb-policy-v1",
                documents=(self._document("规则 A"), self._document("规则 B")),
            )
        with self.assertRaisesRegex(KnowledgeStoreError, "EFFECTIVE_UNTIL_EXPIRED"):
            self.publisher.publish(
                version_key="kb-policy-v2",
                documents=(
                    KnowledgeDocumentInput(
                        source_name="expired-policy-v1",
                        document_kind="POLICY",
                        text="已经过期的规则。",
                        authorization_scope_ref="policy-local-use-v1",
                        effective_until=datetime(2026, 8, 24, tzinfo=UTC),
                    ),
                ),
                now=datetime(2026, 8, 25, tzinfo=UTC),
            )
        with self.assertRaisesRegex(AuthorizedRagError, "MISSING_AUTHORIZED_DOCUMENTS"):
            DatabaseAuthorizedRagService(self.engine).search("售后规则")

    def test_md5_deduplication_blocks_existing_and_same_submission_content(self) -> None:
        original_text = "签收后七天内可以申请退货。"
        self.publisher.publish(
            version_key="kb-md5-original-v1",
            documents=(self._document(original_text),),
            now=datetime(2026, 8, 25, tzinfo=UTC),
        )
        uploaded_copy = KnowledgeDocumentInput(
            source_name="after-sales-policy-copy-v1",
            document_kind="POLICY",
            text=f"  {original_text}  ",
            authorization_scope_ref="policy-local-use-v1",
        )

        duplicates = self.publisher.find_duplicate_document_source_names(
            documents=(uploaded_copy,), now=datetime(2026, 8, 25, tzinfo=UTC)
        )
        with self.assertRaisesRegex(KnowledgeStoreError, "CONTENT_DUPLICATED"):
            self.publisher.publish(
                version_key="kb-md5-copy-v1",
                documents=(uploaded_copy,),
                now=datetime(2026, 8, 25, tzinfo=UTC),
            )
        with self.assertRaisesRegex(KnowledgeStoreError, "CONTENT_DUPLICATED"):
            self.publisher.publish(
                version_key="kb-md5-batch-v1",
                documents=(
                    self._document("批内重复内容"),
                    KnowledgeDocumentInput(
                        source_name="batch-copy-policy-v1",
                        document_kind="POLICY",
                        text="批内重复内容",
                        authorization_scope_ref="policy-local-use-v1",
                    ),
                ),
                now=datetime(2026, 8, 25, tzinfo=UTC),
            )

        with self.engine.connect() as connection:
            stored_md5 = connection.execute(
                select(knowledge_document_version.c.content_md5)
            ).scalar_one()
            published = connection.execute(
                select(knowledge_base_version.c.version_key).where(
                    knowledge_base_version.c.visibility_state == "published",
                    knowledge_base_version.c.retired_at.is_(None),
                )
            ).scalar_one()

        self.assertEqual(duplicates, ("after-sales-policy-copy-v1",))
        self.assertRegex(stored_md5, r"^[0-9a-f]{32}$")
        self.assertEqual(published, "kb-md5-original-v1")

    def test_persists_multimodal_block_metadata_and_retrieves_parent_context(self) -> None:
        publication = self.publisher.publish(
            version_key="kb-multimodal-v1",
            documents=(
                KnowledgeDocumentInput(
                    source_name="public-operation-material-v1",
                    document_kind="SOP",
                    authorization_scope_ref="operations-local-use-v1",
                    content_blocks=(
                        KnowledgeContentBlock(
                            kind="table",
                            title="发货时效表",
                            text="普通商品 | 四十八小时内发货",
                        ),
                        KnowledgeContentBlock(
                            kind="image",
                            title="冷链标签",
                            text="蓝色标签表示冷链商品，需要使用保温箱发货。",
                            asset_ref="media-public-synthetic-cold-chain-v1",
                        ),
                    ),
                ),
            ),
            now=datetime.now(UTC) - timedelta(minutes=1),
        )

        result = DatabaseAuthorizedRagService(self.engine).search("冷链商品如何发货")

        self.assertEqual(publication.document_count, 1)
        self.assertEqual(result.sources[0].content_kind, "image")
        self.assertIsNotNone(result.sources[0].parent_chunk_id)
        self.assertIn("图片说明：", result.sources[0].text)
        self.assertEqual(
            result.evidence.retrieval_contract_version,
            "retrieval-local-sparse-tfidf-vector-parent-child-v4",
        )

    def test_persists_version_scoped_chunking_configuration(self) -> None:
        publication = self.publisher.publish(
            version_key="kb-custom-chunks-v1",
            documents=(self._document("运营规则。" * 100),),
            chunking_config=ChunkingConfig(
                parent_chunk_size=320,
                child_chunk_size=120,
                child_chunk_overlap=36,
            ),
            now=datetime.now(UTC) - timedelta(minutes=1),
        )

        result = DatabaseAuthorizedRagService(self.engine).search("运营规则")

        self.assertEqual(publication.chunking_config.parent_chunk_size, 320)
        self.assertEqual(result.sources[0].content_kind, "text")

    def test_persisted_chunking_configuration_controls_retrieval_chunks(self) -> None:
        publication = self.publisher.publish(
            version_key="kb-configured-retrieval-v1",
            documents=(
                self._document(
                    "开头背景。"
                    + "普通说明。" * 70
                    + "唯一检索词：满额包邮规则。"
                    + "收尾说明。" * 70
                ),
            ),
            chunking_config=ChunkingConfig(
                parent_chunk_size=240,
                child_chunk_size=80,
                child_chunk_overlap=20,
            ),
            now=datetime.now(UTC) - timedelta(minutes=1),
        )

        with self.engine.connect() as connection:
            parent_count = len(
                connection.execute(
                    select(knowledge_parent_chunk.c.parent_chunk_id).where(
                        knowledge_parent_chunk.c.knowledge_base_version_id
                        == publication.knowledge_base_version_id
                    )
                )
                .scalars()
                .all()
            )
            child_vectors = (
                connection.execute(
                    select(knowledge_child_chunk.c.vector_json).where(
                        knowledge_child_chunk.c.knowledge_base_version_id
                        == publication.knowledge_base_version_id
                    )
                )
                .scalars()
                .all()
            )
            stored_index = connection.execute(
                select(knowledge_vector_index.c.document_count).where(
                    knowledge_vector_index.c.knowledge_base_version_id
                    == publication.knowledge_base_version_id
                )
            ).scalar_one()
        with patch("app.authorized_rag.chunk_document", side_effect=AssertionError("query split")):
            result = DatabaseAuthorizedRagService(self.engine).search("满额包邮规则")

        self.assertEqual(publication.chunking_config.parent_chunk_size, 240)
        self.assertGreater(parent_count, 0)
        self.assertGreater(stored_index, 0)
        self.assertEqual(len(child_vectors), stored_index)
        self.assertTrue(all(isinstance(vector, dict) for vector in child_vectors))
        self.assertEqual(
            result.evidence.retrieval_mode,
            "authorized_local_bm25_sparse_tfidf_rrf_parent_child_v4",
        )
        self.assertEqual(len(result.sources), 1)
        self.assertLessEqual(len(result.sources[0].text), 240)
        self.assertLessEqual(len(result.sources[0].matched_text or ""), 80)
        self.assertIn("满额包邮规则", result.sources[0].matched_text or "")
        self.assertIsNotNone(result.sources[0].child_chunk_id)
        self.assertIsNotNone(result.sources[0].parent_chunk_id)

    @staticmethod
    def _document(text: str) -> KnowledgeDocumentInput:
        return KnowledgeDocumentInput(
            source_name="delivery-policy-v1",
            document_kind="POLICY",
            text=text,
            authorization_scope_ref="policy-local-use-v1",
        )


if __name__ == "__main__":
    unittest.main()
