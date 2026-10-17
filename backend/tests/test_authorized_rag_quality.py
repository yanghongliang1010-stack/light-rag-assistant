"""授权 RAG 的 Top-K、跨父块桥接、索引兼容和可答性集成回归。"""

import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app import execution_records  # noqa: F401
from app.auth_bootstrap import metadata
from app.authorized_rag import AuthorizedDocument, AuthorizedRagService, PublishedKnowledgeBase
from app.import_models import knowledge_base_version, knowledge_child_chunk, knowledge_vector_index
from app.knowledge_chunking import ChunkingConfig
from app.knowledge_store import (
    LEGACY_VECTOR_CONTRACT,
    AuthorizedRagError,
    DatabaseAuthorizedRagService,
    KnowledgeBasePublisher,
    KnowledgeDocumentInput,
    _deserialize_sparse_tfidf_index,
    _deserialize_sparse_vector,
)
from app.retrieval import SearchResult
from app.retrieval_answerability import select_answerable_evidence
from evaluation.retrieval_cases import INDEPENDENT_CASES, INDEPENDENT_CORPUS
from sqlalchemy import create_engine, select, update


def public_rag(corpus):
    return AuthorizedRagService(
        PublishedKnowledgeBase(
            knowledge_base_version_id="public-authorized-id",
            version_key="public-authorized-v4",
            retrieval_contract_version="retrieval-local-sparse-tfidf-vector-parent-child-v4",
            visibility_state="published",
            documents=tuple(
                AuthorizedDocument(str(index), source, text)
                for index, (source, text) in enumerate(corpus.items())
            ),
        )
    )


def evaluate_authorized_quality(corpus=INDEPENDENT_CORPUS, questions=INDEPENDENT_CASES):
    rag = public_rag(corpus)
    cases = []
    for case in questions:
        result = rag.search(case.question, top_k=3)
        sources = [source.source for source in result.sources]
        relevant = set(case.relevance)
        passed = bool(relevant.intersection(sources)) if relevant else not sources
        cases.append(
            {
                "case_id": case.case_id,
                "question": case.question,
                "expected_sources": sorted(relevant),
                "returned_sources": sources,
                "passed": passed,
                "answerable": bool(relevant),
                "all_evidence": relevant.issubset(sources) if relevant else not sources,
            }
        )
    return {
        "sample_count": len(cases),
        "passed": sum(case["passed"] for case in cases),
        "complete_evidence_count": sum(case["all_evidence"] for case in cases),
        "unanswerable_count": sum(not case["answerable"] for case in cases),
        "correct_abstention_count": sum(
            not case["answerable"] and case["passed"] for case in cases
        ),
        "failures": [case for case in cases if not case["passed"]],
        "cases": cases,
        "scope": "实际授权本地RAG的候选来源/约束拒答；不代表模型语义回答准确率",
    }


class AuthorizedRagQualityTests(unittest.TestCase):
    def test_composite_subject_matches_separate_evidence_phrases(self):
        sources = [
            SearchResult("研究手稿只提供室内阅览，禁止直接按压装订线。", 1, 1),
            SearchResult("普通图书可以外借。", 0.5, 2),
        ]
        selected = select_answerable_evidence("研究手稿的装订线可以直接按压吗？", sources)
        self.assertEqual([source.position for source in selected], [1])

    def test_required_material_cannot_be_inferred_from_generic_permission(self):
        for document in ("社保卡", "居住证", "驾驶证", "健康证", "护照", "学生证"):
            with self.subTest(document=document):
                sources = [
                    SearchResult("图书借阅必须先登记，读者卡只允许本人使用。", 1, 1),
                    SearchResult(f"首次图书借阅须出示{document}。", 0.5, 2),
                ]
                question = f"从图书馆借阅书籍必须提交{document}吗？"
                self.assertEqual(select_answerable_evidence(question, sources[:1]), [])
                self.assertEqual(
                    [source.position for source in select_answerable_evidence(question, sources)],
                    [2],
                )

    def test_permission_question_needs_explicit_subject_policy(self):
        sources = [
            SearchResult("公开阅览室十点开放。", 1, 1),
            SearchResult("研究手稿只提供室内查阅，禁止外借。", 0.5, 2),
        ]
        selected = select_answerable_evidence("研究手稿可以带走吗？", sources)
        self.assertEqual([source.position for source in selected], [2])

    def test_requested_top_k_keeps_multiple_distinct_evidence(self):
        corpus = {
            f"fact-{index}": f"检索策略依据：阶段{index}分别采用公开技术{index}。"
            for index in range(8)
        }
        rag = public_rag(corpus)
        for k in (1, 2, 3, 5, 8, 10):
            with self.subTest(top_k=k):
                result = rag.search("检索策略依据", top_k=k)
                self.assertEqual(len(result.sources), min(k, 8))
                self.assertEqual(
                    len({source.parent_chunk_id for source in result.sources}), min(k, 8)
                )
                for source in result.sources:
                    self.assertIn(source.text, result.text)
                    self.assertTrue(source.document_version_id)

    def test_special_constraints_cannot_be_answered_with_similar_facts(self):
        result = evaluate_authorized_quality()
        self.assertEqual(result["unanswerable_count"], 6)
        self.assertEqual(result["correct_abstention_count"], 6, result["failures"])
        # 词项检索仍有概念释义残差，单列指标；不能假装已解决所有语义召回。
        self.assertGreaterEqual(result["passed"], 48)

    def test_top_k_boolean_float_and_nonpositive_rejected(self):
        rag = public_rag({"facts": "检索策略按已发布版本执行。"})
        for value in (True, False, 1.1, "3", 0, -1):
            with self.subTest(value=value), self.assertRaises(AuthorizedRagError):
                rag.search("检索策略", top_k=value)

    def test_historical_v3_rebuilt_in_memory_without_changing_published_storage(self):
        with tempfile.TemporaryDirectory(prefix="qa-core-legacy-public-") as directory:
            engine = create_engine(f"sqlite:///{Path(directory) / 'public.sqlite3'}")
            self.addCleanup(engine.dispose)
            metadata.create_all(engine)
            publication = KnowledgeBasePublisher(engine).publish(
                version_key="public-legacy-v3",
                documents=(
                    KnowledgeDocumentInput(
                        source_name="public-policy",
                        document_kind="SOP",
                        authorization_scope_ref="public-synthetic-only",
                        text="库存。销量。发货规则明确。",
                    ),
                ),
                now=datetime.now(UTC) - timedelta(seconds=1),
            )
            with engine.begin() as connection:
                for table in (knowledge_base_version, knowledge_vector_index):
                    column = (
                        table.c.retrieval_contract_version
                        if table is knowledge_base_version
                        else table.c.vectorizer_contract_version
                    )
                    connection.execute(
                        update(table)
                        .where(
                            table.c.knowledge_base_version_id
                            == publication.knowledge_base_version_id
                        )
                        .values({column.name: LEGACY_VECTOR_CONTRACT})
                    )
                connection.execute(update(knowledge_child_chunk).values(vector_json={"存销": 1.0}))
            rag = DatabaseAuthorizedRagService(engine)
            self.assertEqual(rag.search("存销").sources, [])
            self.assertTrue(rag.search("发货规则").sources)
            with engine.connect() as connection:
                self.assertEqual(
                    connection.scalar(select(knowledge_vector_index.c.vectorizer_contract_version)),
                    LEGACY_VECTOR_CONTRACT,
                )
                self.assertEqual(
                    connection.scalar(select(knowledge_child_chunk.c.vector_json)), {"存销": 1.0}
                )

    def test_invalid_stored_vectors_and_document_frequency_rejected(self):
        for value in (float("nan"), float("inf"), -0.1, True, "1"):
            with self.subTest(value=value), self.assertRaises(AuthorizedRagError):
                _deserialize_sparse_vector({"token": value})
        for frequency in (0, -1, True, 4):
            with self.subTest(frequency=frequency), self.assertRaises(AuthorizedRagError):
                _deserialize_sparse_tfidf_index(
                    {"document_count": 3, "document_frequency_json": {"a": frequency}}
                )


def _boundary_case(self, number):
    # 200-char 无分隔父块把“包|邮”分开。桥接须返回两块真实ID，正文恢复原文。
    text = "甲" * 199 + "包邮条件为满一百元，测试批次" + str(number) + "。乙" * 90
    rag = public_rag({"public-boundary": text})
    rag = AuthorizedRagService(
        replace(rag.knowledge_base, chunking_config=ChunkingConfig(200, 80, 24))
    )
    result = rag.search("包邮", top_k=1)
    self.assertEqual(len(result.sources), 1)
    source = result.sources[0]
    self.assertIn("包邮", source.text)
    self.assertEqual(len(source.context_parent_chunk_ids), 2)
    self.assertEqual(source.document_version_id, "0")
    self.assertIn(source.parent_chunk_id, source.context_parent_chunk_ids)


for _number in range(20):
    setattr(
        AuthorizedRagQualityTests,
        f"test_boundary_bridge_{_number:02}",
        lambda self, number=_number: _boundary_case(self, number),
    )
