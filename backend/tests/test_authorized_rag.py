# =============================================================================
# QA Core 模块说明：backend/tests/test_authorized_rag.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""公开合成授权文档上的正式 RAG 边界回归。"""

from __future__ import annotations

import unittest

from app.authorized_rag import (
    AuthorizedDocument,
    AuthorizedRagError,
    AuthorizedRagService,
    PublishedKnowledgeBase,
)


class AuthorizedRagServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.knowledge_base = PublishedKnowledgeBase(
            knowledge_base_version_id="00000000-0000-4000-8000-000000000020",
            version_key="kb-public-synthetic-v1",
            retrieval_contract_version="retrieval-local-v1",
            visibility_state="published",
            documents=(
                AuthorizedDocument(
                    document_version_id="00000000-0000-4000-8000-000000000021",
                    source_name="public-after-sales-sop-v1.txt",
                    text="公开合成售后 SOP：商品签收后七天内可提交退货申请。",
                ),
                AuthorizedDocument(
                    document_version_id="00000000-0000-4000-8000-000000000022",
                    source_name="public-delivery-faq-v1.txt",
                    text="公开合成发货 FAQ：普通商品付款后四十八小时内安排发货。",
                ),
            ),
        )
        self.service = AuthorizedRagService(self.knowledge_base)

    def test_authorized_search_returns_source_score_document_and_kb_versions(self) -> None:
        result = self.service.search("七天内能退货吗")

        self.assertEqual(result.evidence.knowledge_base_version_key, "kb-public-synthetic-v1")
        self.assertEqual(
            result.evidence.retrieval_mode, "authorized_local_bm25_tfidf_rrf_parent_child_v4"
        )
        self.assertLessEqual(len(result.sources), 3)
        self.assertEqual(result.sources[0].source, "public-after-sales-sop-v1.txt")
        self.assertEqual(
            result.sources[0].document_version_id,
            "00000000-0000-4000-8000-000000000021",
        )
        self.assertGreater(result.sources[0].score, 0)
        self.assertIn("知识库版本：kb-public-synthetic-v1", result.text)
        self.assertIn("未调用模型", result.text)

    def test_no_match_returns_no_sources_and_does_not_fabricate_an_answer(self) -> None:
        result = self.service.search("库存实时还剩多少")

        self.assertEqual(result.sources, [])
        self.assertIn("没有足够信息", result.text)
        self.assertIn("kb-public-synthetic-v1", result.text)

    def test_search_orders_primary_evidence_and_returns_up_to_top_k(self) -> None:
        service = AuthorizedRagService(
            PublishedKnowledgeBase(
                knowledge_base_version_id="00000000-0000-4000-8000-000000000030",
                version_key="kb-public-synthetic-v2",
                retrieval_contract_version="retrieval-local-v1",
                visibility_state="published",
                documents=(
                    AuthorizedDocument(
                        document_version_id="00000000-0000-4000-8000-000000000031",
                        source_name="public-live-review-sop-v1.txt",
                        text=(
                            "直播结束后进行运营复盘：先核对商品销量、销售额、订单处理、"
                            "成交变化和售后问题，再与已发布历史数据对比并记录后续改进项，"
                            "逐项确认数据日期、数据版本、商品范围、指标口径、对比基准、异常原因、"
                            "责任人和后续处理计划，形成可追溯、可复查、可执行的完整复盘结论。\n"
                            "售后申请提交后，由运营人员核对订单状态和商品信息，"
                            "无法确认的申请进入人工复核。"
                        ),
                    ),
                    AuthorizedDocument(
                        document_version_id="00000000-0000-4000-8000-000000000032",
                        source_name="public-after-sales-policy-v1.txt",
                        text="售后申请提交后，由运营人员核对订单状态和商品信息。",
                    ),
                ),
            )
        )

        result = service.search("直播结束后如何进行运营复盘？")

        self.assertLessEqual(len(result.sources), 3)
        self.assertEqual(result.sources[0].source, "public-live-review-sop-v1.txt")
        self.assertIn("运营复盘", result.text)
        self.assertIn("售后申请提交后", result.text)
        self.assertIsNotNone(result.sources[0].parent_chunk_id)

    def test_candidate_knowledge_base_and_unapproved_document_are_rejected(self) -> None:
        candidate = PublishedKnowledgeBase(
            knowledge_base_version_id="candidate-kb",
            version_key="kb-candidate",
            retrieval_contract_version="retrieval-local-v1",
            visibility_state="candidate",
            documents=self.knowledge_base.documents,
        )
        unapproved = PublishedKnowledgeBase(
            knowledge_base_version_id="unapproved-kb",
            version_key="kb-unapproved",
            retrieval_contract_version="retrieval-local-v1",
            visibility_state="published",
            documents=(
                AuthorizedDocument(
                    document_version_id="unapproved-doc",
                    source_name="unapproved.txt",
                    text="不能参与检索。",
                    authorization_state="pending",
                ),
            ),
        )

        with self.assertRaisesRegex(AuthorizedRagError, "KNOWLEDGE_BASE_NOT_PUBLISHED"):
            AuthorizedRagService(candidate)
        with self.assertRaisesRegex(AuthorizedRagError, "MISSING_AUTHORIZED_DOCUMENTS"):
            AuthorizedRagService(unapproved)


if __name__ == "__main__":
    unittest.main()
