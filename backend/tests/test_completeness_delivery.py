"""功能完善：合成 SQL、当前版本 CAS、授权复用和维护 API 回归。"""

import unittest
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from app.auth_bootstrap import app_user, hash_password
from app.auth_service import AuthenticationService
from app.import_models import knowledge_document, knowledge_document_version
from app.knowledge_store import KnowledgeDocumentInput, KnowledgeStoreError
from app.web_security import CSRF_COOKIE_NAME, CSRF_HEADER_NAME
from fastapi.testclient import TestClient
from sqlalchemy import update
from tests import test_knowledge_store
from tests.test_authorized_rag_quality import evaluate_authorized_quality


class KnowledgeIncrementalTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_knowledge_store.KnowledgeStoreTests(
            "test_list_versions_returns_only_safe_registration_metadata"
        )
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.publisher = self.fixture.publisher
        self.a = KnowledgeDocumentInput(
            "public-delivery", "POLICY", "public-local", "付款后二十四小时发货。"
        )
        self.b = KnowledgeDocumentInput(
            "public-returns", "POLICY", "public-local", "签收后七天可以退货。"
        )
        self.first = self.publisher.publish(version_key="public-v1", documents=(self.a,))
        self.ref = self.publisher.list_versions()[0].documents[0].document_version_id

    def publish(self, documents=(), references=None, base=None, version="public-v2"):
        return self.publisher.publish(
            version_key=version,
            documents=documents,
            base_version_id=base or self.first.knowledge_base_version_id,
            retained_document_version_ids=(self.ref,) if references is None else references,
        )

    def active(self):
        return [
            v
            for v in self.publisher.list_versions()
            if not v.retired_at and v.visibility_state == "published"
        ]

    def test_append_keeps_old_document_identity_and_sources(self):
        result = self.publish((self.b,))
        self.assertEqual(result.document_count, 2)
        self.assertEqual(
            [d.source_name for d in self.active()[0].documents],
            ["public-delivery", "public-returns"],
        )
        self.assertEqual(self.active()[0].documents[0].document_version_id, self.ref)

    def test_reference_only_rebuild_is_valid(self):
        self.assertEqual(self.publish().document_count, 1)

    def test_explicit_remove_and_replace_same_name(self):
        replacement = KnowledgeDocumentInput(
            "public-delivery", "POLICY", "public-local", "付款后十二小时发货。"
        )
        self.publish((replacement,), references=())
        self.assertNotEqual(self.active()[0].documents[0].document_version_id, self.ref)

    def test_retaining_same_name_and_uploading_replacement_is_rejected(self):
        with self.assertRaisesRegex(KnowledgeStoreError, "SOURCE_DUPLICATED"):
            self.publish(
                (
                    KnowledgeDocumentInput(
                        "public-delivery", "POLICY", "public-local", "付款后十二小时发货。"
                    ),
                )
            )
        self.assertEqual(self.active()[0].version_key, "public-v1")

    def test_raw_upload_duplicate_still_rejected(self):
        with self.assertRaisesRegex(KnowledgeStoreError, "CONTENT_DUPLICATED"):
            self.publish((self.a,), references=())

    def test_unknown_or_repeated_reference_is_rejected(self):
        for refs in [("unknown-id",), (self.ref, self.ref)]:
            with self.subTest(references=refs), self.assertRaises(KnowledgeStoreError):
                self.publish(references=refs)
        self.assertEqual(len(self.publisher.list_versions()), 1)

    def test_historical_base_cannot_overwrite_new_publication(self):
        self.publish((self.b,))
        with self.assertRaisesRegex(KnowledgeStoreError, "BASE_CHANGED"):
            self.publish(version="public-v3")
        self.assertEqual(self.active()[0].version_key, "public-v2")

    def test_revoked_expired_and_retired_references_rejected(self):
        changes = [
            {"authorization_state": "revoked"},
            {"effective_until": datetime.now(UTC) - timedelta(days=1)},
            {"retired_at": datetime.now(UTC)},
            {"effective_from": datetime.now(UTC) + timedelta(days=1)},
        ]
        for values in changes:
            with self.subTest(values=list(values)):
                with self.fixture.engine.begin() as c:
                    c.execute(
                        update(knowledge_document_version)
                        .where(knowledge_document_version.c.document_version_id == self.ref)
                        .values(
                            authorization_state="authorized",
                            effective_until=None,
                            retired_at=None,
                            effective_from=datetime.now(UTC) - timedelta(days=1),
                        )
                    )
                    c.execute(
                        update(knowledge_document_version)
                        .where(knowledge_document_version.c.document_version_id == self.ref)
                        .values(**values)
                    )
                with self.assertRaisesRegex(KnowledgeStoreError, "REFERENCE_UNAVAILABLE"):
                    self.publish()
                self.assertFalse(self.publisher.list_versions()[0].documents[0].reusable)
        self.assertEqual(self.active()[0].version_key, "public-v1")

    def test_retired_document_reference_rejected(self):
        with self.fixture.engine.begin() as c:
            c.execute(update(knowledge_document).values(retired_at=datetime.now(UTC)))
        with self.assertRaisesRegex(KnowledgeStoreError, "REFERENCE_UNAVAILABLE"):
            self.publish()

    def test_index_failure_rolls_back_new_version_and_retirement(self):
        with patch(
            "app.knowledge_store._persist_knowledge_vector_index",
            side_effect=RuntimeError("synthetic-index"),
        ):
            with self.assertRaises(RuntimeError):
                self.publish((self.b,))
        self.assertEqual(len(self.publisher.list_versions()), 1)
        self.assertEqual(self.active()[0].version_key, "public-v1")

    def test_cleanup_failure_preserves_commit_and_retry_does_not_republish(self):
        self.publisher.cache_invalidator = lambda: (_ for _ in ()).throw(
            RuntimeError("synthetic-cache")
        )
        self.assertEqual(self.publish((self.b,)).cache_cleanup_state, "best_effort_failed")
        before = len(self.publisher.list_versions())
        self.publisher.cache_invalidator = lambda: None
        self.publisher.retry_cache_cleanup()
        self.publisher.retry_cache_cleanup()
        self.assertEqual(len(self.publisher.list_versions()), before)

    def test_metadata_excludes_content_and_digest(self):
        self.assertEqual(self.publisher.list_versions()[0].published_at.tzinfo, UTC)
        summary = self.publisher.list_versions()[0].documents[0]
        self.assertTrue(summary.document_version_id)
        self.assertFalse(hasattr(summary, "text"))
        self.assertFalse(hasattr(summary, "content_md5"))

    def test_reference_membership_not_just_document_id(self):
        second = self.publish((self.b,), references=())
        with self.assertRaisesRegex(KnowledgeStoreError, "REFERENCE_UNAVAILABLE"):
            self.publish(
                references=(self.ref,), base=second.knowledge_base_version_id, version="public-v3"
            )


class KnowledgeMaintenanceApiTests(unittest.TestCase):
    def setUp(self):
        KnowledgeIncrementalTests.setUp(self)
        from app import main

        with self.fixture.engine.begin() as connection:
            connection.execute(
                app_user.insert().values(
                    user_id=str(uuid4()),
                    login_name="public.owner",
                    password_hash=hash_password("Public-Only-2026!"),
                    account_state="active",
                    failed_login_count=0,
                    created_at=datetime.now(UTC),
                )
            )
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(
            patch.object(main, "auth_service", AuthenticationService(self.fixture.engine))
        )
        self.stack.enter_context(patch.object(main, "knowledge_publisher", self.publisher))
        self.client = self.stack.enter_context(TestClient(main.app))
        self.client.post(
            "/api/v1/auth/login",
            json={"login_name": "public.owner", "password": "Public-Only-2026!"},
        ).raise_for_status()
        self.headers = {CSRF_HEADER_NAME: self.client.cookies[CSRF_COOKIE_NAME]}

    def test_api_reference_only_and_append(self):
        response = self.client.post(
            "/api/v1/knowledge-bases",
            headers=self.headers,
            json={
                "version_key": "public-api-v2",
                "base_version_id": self.first.knowledge_base_version_id,
                "retained_document_version_ids": [self.ref],
                "documents": [],
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["document_count"], 1)

    def test_api_cache_retry_auth_and_csrf(self):
        with TestClient(self.client.app) as anonymous:
            self.assertEqual(
                anonymous.post("/api/v1/knowledge-bases/cache-cleanup").status_code, 401
            )
        self.assertEqual(self.client.post("/api/v1/knowledge-bases/cache-cleanup").status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/v1/knowledge-bases/cache-cleanup", headers=self.headers
            ).status_code,
            200,
        )

    def test_api_cache_failure_is_controlled_and_retryable(self):
        self.publisher.cache_invalidator = lambda: (_ for _ in ()).throw(
            RuntimeError("secret-synthetic-error")
        )
        response = self.client.post("/api/v1/knowledge-bases/cache-cleanup", headers=self.headers)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.headers["retry-after"], "1")
        self.assertNotIn("secret", response.text)

    def test_file_preview_is_authenticated_and_does_not_publish(self):
        response = self.client.post(
            "/api/v1/knowledge-bases/file-preview",
            headers=self.headers,
            files={"file": ("public.txt", "公开预览文本".encode(), "text/plain")},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["text"], "公开预览文本")
        self.assertEqual(len(self.publisher.list_versions()), 1)
        denied = self.client.post(
            "/api/v1/knowledge-bases/file-preview",
            files={"file": ("public.txt", b"public", "text/plain")},
        )
        self.assertEqual(denied.status_code, 403)

    def test_api_stale_base_and_unavailable_reference(self):
        self.publisher.publish(version_key="public-api-new", documents=(self.b,))
        response = self.client.post(
            "/api/v1/knowledge-bases",
            headers=self.headers,
            json={
                "version_key": "public-conflict",
                "base_version_id": self.first.knowledge_base_version_id,
                "retained_document_version_ids": [self.ref],
            },
        )
        self.assertEqual(response.status_code, 409)
        self.assertNotIn("public-conflict", [v.version_key for v in self.publisher.list_versions()])

    def test_history_api_filter_and_page_limits(self):
        self.publisher.publish(version_key="public-next", documents=(self.b,))
        response = self.client.get("/api/v1/knowledge-bases?limit=1&offset=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["version_key"], "public-v1")
        current = self.client.get("/api/v1/knowledge-bases?current_only=true").json()
        self.assertEqual(len(current), 1)
        self.assertEqual(current[0]["version_key"], "public-next")
        self.assertEqual(self.client.get("/api/v1/knowledge-bases?offset=-1").status_code, 422)
        self.assertEqual(self.client.get("/api/v1/knowledge-bases?query=nonexistent").json(), [])

    def test_publish_response_exposes_maintenance_failure_after_commit(self):
        self.publisher.cache_invalidator = lambda: (_ for _ in ()).throw(
            RuntimeError("synthetic-cache")
        )
        response = self.client.post(
            "/api/v1/knowledge-bases",
            headers=self.headers,
            json={
                "version_key": "public-cache-fail",
                "base_version_id": self.first.knowledge_base_version_id,
                "retained_document_version_ids": [self.ref],
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["cache_cleanup_state"], "best_effort_failed")


class FullEvidenceQualityTests(unittest.TestCase):
    def test_existing_public_regression_requires_all_evidence_and_abstentions(self):
        result = evaluate_authorized_quality()
        self.assertEqual(result["passed"], 52)
        self.assertEqual(
            result["complete_evidence_count"],
            52,
            [c for c in result["cases"] if not c["all_evidence"]],
        )
        self.assertEqual(result["correct_abstention_count"], 6)

    def test_new_public_scenarios_require_complete_sources(self):
        from evaluation.completeness_cases import CORPUS, cases
        from tests.test_authorized_rag_quality import public_rag

        rag = public_rag(CORPUS)
        for question, expected in cases():
            with self.subTest(question=question):
                sources = {item.source for item in rag.search(question, top_k=3).sources}
                self.assertTrue(expected.issubset(sources), (expected, sources))

    def test_priority_permission_evidence_precedes_auxiliary_version(self):
        from evaluation.retrieval_cases import INDEPENDENT_CORPUS
        from tests.test_authorized_rag_quality import public_rag

        result = public_rag(INDEPENDENT_CORPUS).search("研究报告发布和公开访问分别由哪个角色负责？")
        self.assertEqual(result.sources[0].source, "archive_permission")


class HistoryPaginationTests(unittest.TestCase):
    def test_knowledge_history_beyond_twenty_and_current_reference(self):
        fixture = test_knowledge_store.KnowledgeStoreTests(
            "test_list_versions_returns_only_safe_registration_metadata"
        )
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        publisher = fixture.publisher
        previous = publisher.publish(
            version_key="history-v0", documents=(fixture._document("公开历史正文"),)
        )
        reference = publisher.list_versions()[0].documents[0].document_version_id
        for index in range(1, 26):
            previous = publisher.publish(
                version_key=f"history-v{index}",
                documents=(),
                base_version_id=previous.knowledge_base_version_id,
                retained_document_version_ids=(reference,),
            )
        first = publisher.list_versions(limit=20)
        second = publisher.list_versions(limit=20, offset=20)
        self.assertEqual((len(first), len(second)), (20, 6))
        self.assertFalse({v.version_key for v in first}.intersection(v.version_key for v in second))
        self.assertEqual(publisher.list_versions(current_only=True)[0].version_key, "history-v25")
        self.assertEqual(publisher.list_versions(query="history-v24")[0].version_key, "history-v24")
        self.assertEqual(publisher.list_versions(query="%"), ())

    def test_task_paging_server_filters_and_owner_boundaries(self):
        from app.import_models import import_batch, import_task
        from app.import_status import ImportStatusService
        from sqlalchemy import select
        from tests import test_import_status as f

        fixture = f.ImportStatusTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        with fixture.engine.begin() as connection:
            original = dict(
                connection.execute(
                    select(import_batch).where(import_batch.c.batch_id == f.OWNER_BATCH_ID)
                )
                .mappings()
                .one()
            )
            for index in range(25):
                batch_id = str(uuid4())
                connection.execute(
                    import_batch.insert().values(
                        **{
                            **original,
                            "batch_id": batch_id,
                            "source_export_id": f"public-history-{index}",
                            "idempotency_key": f"public-history-{index}",
                        }
                    )
                )
                connection.execute(
                    import_task.insert().values(
                        task_id=str(uuid4()),
                        batch_id=batch_id,
                        attempt_no=1,
                        manifest_fingerprint="c" * 64,
                        task_type="INGEST_AND_PUBLISH",
                        state="failed" if index % 2 else "completed",
                        failure_code="CANCELLED_BY_OWNER" if index == 1 else None,
                        created_at=f.NOW + timedelta(seconds=index + 1),
                        state_changed_at=f.NOW,
                        created_by_user_id=f.OWNER_ID,
                    )
                )
        service = ImportStatusService(fixture.engine)
        first = service.list_for_user(f.OWNER_ID, limit=20)
        second = service.list_for_user(f.OWNER_ID, limit=20, offset=20)
        self.assertEqual((len(first), len(second)), (20, 6))
        self.assertFalse({t.task_id for t in first}.intersection(t.task_id for t in second))
        self.assertEqual(len(service.list_for_user(f.OWNER_ID, state_filter="cancelled")), 1)
        self.assertTrue(
            all(
                t.state == "completed"
                for t in service.list_for_user(f.OWNER_ID, state_filter="completed")
            )
        )
        self.assertNotIn(f.OTHER_TASK_ID, {t.task_id for t in first + second})
        self.assertEqual(service.list_for_user(f.OWNER_ID, query=f.OTHER_TASK_ID), [])
