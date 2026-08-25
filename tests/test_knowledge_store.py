"""持久化授权知识库的公开合成回归。"""

from __future__ import annotations

import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import create_engine, select

from app import import_models  # noqa: F401
from app.auth_bootstrap import metadata
from app.authorized_rag import AuthorizedRagError
from app.import_models import knowledge_base_version
from app.knowledge_store import (
    DatabaseAuthorizedRagService,
    KnowledgeBasePublisher,
    KnowledgeDocumentInput,
    KnowledgeStoreError,
)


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
