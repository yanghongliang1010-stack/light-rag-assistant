# =============================================================================
# QA Core 模块说明：backend/tests/test_service.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import os
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

os.environ["RAG_PROVIDER"] = "local"
from unittest.mock import patch

from app.ai_metrics import ai_runtime_metrics
from app.authorized_rag import (
    AuthorizedDocument,
    AuthorizedRagResult,
    AuthorizedRagService,
    PublishedKnowledgeBase,
    RagEvidence,
)
from app.commerce import CommerceStore
from app.document_store import DocumentStore
from app.memory import ConversationMemory
from app.mixed_analysis import MixedAnalysisService, MixedModelAnswer, MixedModelError
from app.mock_system import build_mock_system_services
from app.retrieval import SearchResult
from app.routing import Intent
from app.service import EcommerceAssistant
from app.structured_metrics import (
    ControlledMetricQueryService,
    MetricName,
    MetricQueryPlan,
    MetricQueryResult,
    StructuredMetricError,
)
from tests.factories import synthetic_document, write_commerce_fixture


class EcommerceAssistantTests(unittest.TestCase):
    def setUp(self) -> None:
        ai_runtime_metrics.reset()
        self.directory = tempfile.TemporaryDirectory()
        root = write_commerce_fixture(Path(self.directory.name))
        self.documents = DocumentStore(root / "documents")
        filename, content = synthetic_document(filename="faq.txt")
        self.documents.add(filename, content)
        self.memory = ConversationMemory()
        self.assistant = EcommerceAssistant(self.documents, CommerceStore(root), self.memory)

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_product_tool_returns_real_mock_data(self) -> None:
        result = self.assistant.handle("s1", "P1001 商品多少钱？")
        self.assertEqual(result.decision.intent, Intent.PRODUCT_QUERY)
        self.assertEqual(result.tool_name, "get_product")
        self.assertIn("399.00", result.answer)
        self.assertIn("内置商品目录 v1", result.answer)

    def test_product_followup_uses_same_session_fact(self) -> None:
        self.assistant.handle("s1", "查询商品 P1001")
        result = self.assistant.handle("s1", "它的价格是多少？")
        self.assertIn("P1001", result.resolved_question)
        self.assertIn("399.00", result.answer)

    def test_product_strategy_uses_product_and_performance_evidence(self) -> None:
        services = build_mock_system_services()
        assistant = EcommerceAssistant(
            self.documents,
            services.commerce,
            ConversationMemory(),
            product_performance=services.product_performance,
        )
        assistant.handle("s1", "查询 P1001 商品资料")

        result = assistant.handle("s1", "帮我分析一下这个耳机怎么卖好一些")

        self.assertEqual(result.decision.intent, Intent.PRODUCT_ANALYSIS)
        self.assertEqual(result.answer_mode, "product_analysis")
        self.assertEqual(result.tool_names, ("get_product", "get_product_performance"))
        self.assertIn("5586.00 CNY", result.answer)
        self.assertIn("竞品、投放、退款", result.answer)
        self.assertIn("P1001", result.resolved_question)

    def test_product_strategy_refuses_to_invent_performance_without_snapshot(self) -> None:
        result = self.assistant.handle("s1", "分析 P1001 怎么卖得更好")

        self.assertEqual(result.decision.intent, Intent.PRODUCT_ANALYSIS)
        self.assertEqual(result.answer_mode, "evidence_unavailable")
        self.assertEqual(result.degraded_reason, "MISSING_PRODUCT_PERFORMANCE_SNAPSHOT")
        self.assertNotIn("5586", result.answer)

    def test_unavailable_route_does_not_fall_back_to_demo_inventory(self) -> None:
        result = self.assistant.handle("s1", "现在实时库存是多少")
        self.assertEqual(result.decision.intent, Intent.UNAVAILABLE)
        self.assertEqual(result.answer_mode, "evidence_unavailable")
        self.assertEqual(result.degraded_reason, "MISSING_INVENTORY_SNAPSHOT")
        self.assertEqual(result.sources, [])
        self.assertIn("库存快照", result.answer)

    def test_inventory_claim_in_memory_does_not_replace_missing_inventory_evidence(self) -> None:
        self.assistant.handle("s1", "P1001 库存是 999")

        result = self.assistant.handle("s1", "它的库存是多少？")

        self.assertEqual(result.answer_mode, "evidence_unavailable")
        self.assertEqual(result.degraded_reason, "MISSING_INVENTORY_SNAPSHOT")
        self.assertNotIn("999", result.answer)

    def test_clarify_route_does_not_calculate_a_metric(self) -> None:
        result = self.assistant.handle("s1", "今天销售额与往期对比")
        self.assertEqual(result.decision.intent, Intent.CLARIFY)
        self.assertEqual(result.answer_mode, "clarify_required")
        self.assertEqual(result.degraded_reason, "MISSING_QUERY_SCOPE")
        self.assertIn("补充", result.answer)

    def test_structured_metric_uses_controlled_service_when_configured(self) -> None:
        controlled_service = unittest.mock.create_autospec(
            ControlledMetricQueryService, instance=True
        )
        controlled_service.execute_question.return_value = MetricQueryResult(
            plan=MetricQueryPlan(
                metric=MetricName.SALES_AMOUNT,
                business_dates=(date(2026, 1, 14), date(2026, 1, 15)),
                source_system="public-synthetic",
            ),
            data_version_id="00000000-0000-4000-8000-000000000010",
            data_version_key="public-synthetic-v1",
            values_by_date=(
                (date(2026, 1, 14), Decimal("190.00")),
                (date(2026, 1, 15), Decimal("135.00")),
            ),
        )
        memory = ConversationMemory()
        memory.record("s1", "请记住 2026-01-14 销售额是 999 元", "999 元")
        assistant = EcommerceAssistant(
            self.documents,
            self.assistant.commerce,
            memory,
            structured_metrics=controlled_service,
        )

        result = assistant.handle("s1", "比较 2026-01-14 与 2026-01-15 的销售额")

        controlled_service.execute_question.assert_called_once_with(
            "比较 2026-01-14 与 2026-01-15 的销售额"
        )
        self.assertEqual(result.answer_mode, "controlled_metric")
        self.assertIn("SUM(recorded_sales_amount)", result.answer)
        self.assertIn("public-synthetic-v1", result.answer)
        self.assertNotIn("999", result.answer)
        self.assertIsNotNone(result.metric_evidence)

    def test_after_sales_rule_uses_authorized_document_not_memory_claim(self) -> None:
        authorized_rag = AuthorizedRagService(
            PublishedKnowledgeBase(
                knowledge_base_version_id="kb-id",
                version_key="kb-policy-v1",
                retrieval_contract_version="retrieval-local-v1",
                visibility_state="published",
                documents=(
                    AuthorizedDocument(
                        document_version_id="doc-id",
                        source_name="after-sales-policy-v1",
                        text="售后申请提交后由运营人员核对订单状态与商品信息。",
                    ),
                ),
            )
        )
        assistant = EcommerceAssistant(
            self.documents,
            self.assistant.commerce,
            self.memory,
            authorized_rag=authorized_rag,
        )
        assistant.handle("s1", "请记住售后规则是无限期退款")

        result = assistant.handle("s1", "售后规则是什么？")

        self.assertEqual(result.answer_mode, "authorized_rag")
        self.assertEqual(result.sources[0].source, "after-sales-policy-v1")
        self.assertNotIn("无限期", result.answer)

    def test_rag_document_uses_only_authorized_knowledge_base_when_configured(self) -> None:
        authorized_rag = AuthorizedRagService(
            PublishedKnowledgeBase(
                knowledge_base_version_id="kb-id",
                version_key="kb-public-synthetic-v1",
                retrieval_contract_version="retrieval-local-v1",
                visibility_state="published",
                documents=(
                    AuthorizedDocument(
                        document_version_id="doc-id",
                        source_name="public-policy.txt",
                        text="公开合成政策：商品签收后七天内可以申请退货。",
                    ),
                ),
            )
        )
        assistant = EcommerceAssistant(
            self.documents,
            self.assistant.commerce,
            ConversationMemory(),
            authorized_rag=authorized_rag,
        )

        result = assistant.handle("s1", "七天无理由规则是什么？")

        self.assertEqual(result.answer_mode, "authorized_rag")
        self.assertEqual(result.sources[0].source, "public-policy.txt")
        self.assertEqual(result.sources[0].document_version_id, "doc-id")
        self.assertIsNotNone(result.rag_evidence)
        self.assertEqual(result.rag_evidence.knowledge_base_version_key, "kb-public-synthetic-v1")

    def test_rag_document_without_a_matching_authorized_source_is_refused(self) -> None:
        authorized_rag = AuthorizedRagService(
            PublishedKnowledgeBase(
                knowledge_base_version_id="kb-id",
                version_key="kb-public-synthetic-v1",
                retrieval_contract_version="retrieval-local-v1",
                visibility_state="published",
                documents=(
                    AuthorizedDocument(
                        document_version_id="doc-id",
                        source_name="public-policy.txt",
                        text="公开合成配送说明：订单付款后四十八小时内发货。",
                    ),
                ),
            )
        )
        assistant = EcommerceAssistant(
            self.documents,
            self.assistant.commerce,
            ConversationMemory(),
            authorized_rag=authorized_rag,
        )

        result = assistant.handle("s1", "七天无理由规则是什么？")

        self.assertEqual(result.answer_mode, "evidence_unavailable")
        self.assertEqual(result.degraded_reason, "MISSING_AUTHORIZED_AFTERSALES_RULES")
        self.assertIn("售后规则", result.answer)
        self.assertIsNotNone(result.rag_evidence)
        snapshot = ai_runtime_metrics.snapshot()
        self.assertEqual(snapshot["rag_no_result_count"], 1)

    def test_aftersales_rule_question_without_authorized_rag_uses_dedicated_reason_code(
        self,
    ) -> None:
        assistant = EcommerceAssistant(
            self.documents,
            self.assistant.commerce,
            ConversationMemory(),
        )

        result = assistant.handle("s1", "售后规则是怎么样的？")

        self.assertEqual(result.answer_mode, "evidence_unavailable")
        self.assertEqual(result.degraded_reason, "MISSING_AUTHORIZED_AFTERSALES_RULES")
        self.assertIn("售后规则文档", result.answer)

    def test_structured_query_without_a_published_version_is_refused(self) -> None:
        controlled_service = unittest.mock.create_autospec(
            ControlledMetricQueryService, instance=True
        )
        controlled_service.execute_question.side_effect = StructuredMetricError(
            "NO_PUBLISHED_DATA_VERSION"
        )
        assistant = EcommerceAssistant(
            self.documents,
            self.assistant.commerce,
            ConversationMemory(),
            structured_metrics=controlled_service,
        )

        result = assistant.handle("s1", "查询 2026-01-14 的销售额")

        self.assertEqual(result.answer_mode, "evidence_unavailable")
        self.assertEqual(result.degraded_reason, "NO_PUBLISHED_DATA_VERSION")
        self.assertIn("尚无已发布的数据批次", result.answer)

    def test_mixed_analysis_returns_model_organized_answer_after_both_evidence_sources(
        self,
    ) -> None:
        metric_result = MetricQueryResult(
            plan=MetricQueryPlan(
                metric=MetricName.SALES_AMOUNT,
                business_dates=(date(2026, 1, 14), date(2026, 1, 15)),
                source_system="public-synthetic",
            ),
            data_version_id="data-id",
            data_version_key="data-public-synthetic-v1",
            values_by_date=(
                (date(2026, 1, 14), Decimal("190")),
                (date(2026, 1, 15), Decimal("135")),
            ),
        )
        rag_result = AuthorizedRagResult(
            text="授权 SOP 证据。",
            sources=[SearchResult(text="SOP", score=0.8, position=1, source="public-sop.txt")],
            evidence=RagEvidence(
                knowledge_base_version_id="kb-id",
                knowledge_base_version_key="kb-public-synthetic-v1",
                retrieval_contract_version="retrieval-local-v1",
                retrieval_mode="authorized_local_tfidf",
            ),
        )
        mixed_analysis = MixedAnalysisService(_MetricsStub(metric_result), _RagStub(rag_result))
        recorder = _ExecutionRecorderStub()
        assistant = EcommerceAssistant(
            self.documents,
            self.assistant.commerce,
            ConversationMemory(),
            mixed_analysis=mixed_analysis,
            mixed_evidence_composer=_ModelComposerStub("模型按证据组织的回答。"),
            execution_recorder=recorder,
        )

        result = assistant.handle("s1", "比较 2026-01-14 与 2026-01-15 的销售额并参考运营 SOP")

        self.assertEqual(result.answer_mode, "mixed_model_organized")
        self.assertIsNone(result.degraded_reason)
        self.assertEqual(result.answer, "模型按证据组织的回答。")
        self.assertIsNotNone(result.metric_evidence)
        self.assertIsNotNone(result.rag_evidence)
        snapshot = ai_runtime_metrics.snapshot()
        self.assertEqual(snapshot["model_success_count"], 1)
        self.assertEqual(snapshot["degraded_response_count"], 0)
        self.assertEqual(len(recorder.records), 1)
        recorded = recorder.records[0]
        self.assertEqual(recorded.data_version_id, "data-id")
        self.assertEqual(recorded.knowledge_base_version_id, "kb-id")
        self.assertEqual(recorded.prompt_contract_version, "prompt-mixed-organizer-v1")
        self.assertEqual(recorded.model_runtime_ref, "public-synthetic-model")

    def test_mixed_analysis_keeps_evidence_only_when_model_is_unavailable(self) -> None:
        metric_result = MetricQueryResult(
            plan=MetricQueryPlan(
                metric=MetricName.SALES_AMOUNT,
                business_dates=(date(2026, 1, 14), date(2026, 1, 15)),
                source_system="public-synthetic",
            ),
            data_version_id="data-id",
            data_version_key="data-public-synthetic-v1",
            values_by_date=(
                (date(2026, 1, 14), Decimal("190")),
                (date(2026, 1, 15), Decimal("135")),
            ),
        )
        rag_result = AuthorizedRagResult(
            text="授权 SOP 证据。",
            sources=[SearchResult(text="SOP", score=0.8, position=1, source="public-sop.txt")],
            evidence=RagEvidence(
                knowledge_base_version_id="kb-id",
                knowledge_base_version_key="kb-public-synthetic-v1",
                retrieval_contract_version="retrieval-local-v1",
                retrieval_mode="authorized_local_tfidf",
            ),
        )
        assistant = EcommerceAssistant(
            self.documents,
            self.assistant.commerce,
            ConversationMemory(),
            mixed_analysis=MixedAnalysisService(_MetricsStub(metric_result), _RagStub(rag_result)),
            mixed_evidence_composer=_FailingModelComposer(),
        )

        result = assistant.handle("s1", "比较 2026-01-14 与 2026-01-15 的销售额并参考运营 SOP")

        self.assertEqual(result.answer_mode, "mixed_evidence_only")
        self.assertIn("未生成经营结论", result.answer)
        self.assertEqual(result.degraded_reason, "MODEL_UNAVAILABLE:synthetic")

    def test_mixed_analysis_falls_back_to_local_evidence_when_external_model_fails(self) -> None:
        metric_result = MetricQueryResult(
            plan=MetricQueryPlan(
                metric=MetricName.SALES_AMOUNT,
                business_dates=(date(2026, 1, 14), date(2026, 1, 15)),
                source_system="public-synthetic",
            ),
            data_version_id="data-id",
            data_version_key="data-public-synthetic-v1",
            values_by_date=(
                (date(2026, 1, 14), Decimal("190")),
                (date(2026, 1, 15), Decimal("135")),
            ),
        )
        rag_result = AuthorizedRagResult(
            text="授权 SOP 证据。",
            sources=[SearchResult(text="SOP", score=0.8, position=1, source="public-sop.txt")],
            evidence=RagEvidence(
                knowledge_base_version_id="kb-id",
                knowledge_base_version_key="kb-public-synthetic-v1",
                retrieval_contract_version="retrieval-local-v1",
                retrieval_mode="authorized_local_tfidf",
            ),
        )
        assistant = EcommerceAssistant(
            self.documents,
            self.assistant.commerce,
            ConversationMemory(),
            mixed_analysis=MixedAnalysisService(_MetricsStub(metric_result), _RagStub(rag_result)),
            mixed_evidence_composer=_ExternalFailingModelComposer(),
        )

        result = assistant.handle("s1", "比较 2026-01-14 与 2026-01-15 的销售额并参考运营 SOP")

        self.assertEqual(result.answer_mode, "mixed_local_evidence_fallback")
        self.assertEqual(
            result.degraded_reason,
            "EXTERNAL_MODEL_UNAVAILABLE_FALLBACK_LOCAL_EVIDENCE",
        )
        self.assertIn("云端模型暂时不可用", result.answer)
        self.assertIn("【结构化事实】", result.answer)
        self.assertIn("【授权文档证据（本地检索）】", result.answer)
        snapshot = ai_runtime_metrics.snapshot()
        self.assertEqual(snapshot["model_failure_by_mode"]["external"], 1)  # type: ignore[index]
        self.assertEqual(snapshot["degraded_response_count"], 1)
        self.assertEqual(result.sources[0].source, "public-sop.txt")
        self.assertIsNotNone(result.metric_evidence)
        self.assertIsNotNone(result.rag_evidence)

    def test_mixed_analysis_without_relevant_document_evidence_is_refused_before_model(
        self,
    ) -> None:
        metric_result = MetricQueryResult(
            plan=MetricQueryPlan(
                metric=MetricName.SALES_AMOUNT,
                business_dates=(date(2026, 1, 14), date(2026, 1, 15)),
                source_system="public-synthetic",
            ),
            data_version_id="data-id",
            data_version_key="data-public-synthetic-v1",
            values_by_date=(
                (date(2026, 1, 14), Decimal("190")),
                (date(2026, 1, 15), Decimal("135")),
            ),
        )
        rag_result = AuthorizedRagResult(
            text="已授权资料中没有足够信息。",
            sources=[],
            evidence=RagEvidence(
                knowledge_base_version_id="kb-id",
                knowledge_base_version_key="kb-public-synthetic-v1",
                retrieval_contract_version="retrieval-local-v1",
                retrieval_mode="authorized_local_tfidf",
            ),
        )
        assistant = EcommerceAssistant(
            self.documents,
            self.assistant.commerce,
            ConversationMemory(),
            mixed_analysis=MixedAnalysisService(_MetricsStub(metric_result), _RagStub(rag_result)),
            mixed_evidence_composer=_ModelComposerNeverCalled(),
        )

        result = assistant.handle("s1", "比较 2026-01-14 与 2026-01-15 的销售额并参考运营 SOP")

        self.assertEqual(result.answer_mode, "evidence_unavailable")
        self.assertEqual(result.degraded_reason, "NO_RELEVANT_AUTHORIZED_EVIDENCE")
        self.assertIn("没有与该问题直接相关", result.answer)

    def test_order_tool_returns_readonly_mock_data(self) -> None:
        result = self.assistant.handle("s1", "订单 ORD-10001 的物流？")
        self.assertEqual(result.tool_name, "get_order")
        self.assertIn("杭州中转", result.answer)

    def test_unknown_order_is_explained(self) -> None:
        result = self.assistant.handle("s1", "查询订单 ORD-99999")
        self.assertIn("未找到", result.answer)

    def test_order_without_id_asks_for_id(self) -> None:
        result = self.assistant.handle("s1", "帮我查询订单")
        self.assertIn("请提供订单编号", result.answer)

    def test_refund_never_mutates_order(self) -> None:
        before = self.assistant.commerce.get_order("ORD-10001")
        result = self.assistant.handle("s1", "给 ORD-10001 退款")
        after = self.assistant.commerce.get_order("ORD-10001")
        self.assertTrue(result.needs_human_confirmation)
        self.assertEqual(result.tool_name, "request_human_confirmation")
        self.assertEqual(before, after)

    def test_document_list_uses_local_tool(self) -> None:
        result = self.assistant.handle("s1", "我上传了哪些文档？")
        self.assertEqual(result.tool_name, "list_documents")
        self.assertIn("faq.txt", result.answer)

    def test_document_upload_intent_explains_endpoint(self) -> None:
        result = self.assistant.handle("s1", "如何上传文档？")
        self.assertEqual(result.tool_name, "explain_document_upload")
        self.assertIn("/api/v1/documents", result.answer)

    def test_knowledge_qa_works_without_api_key(self) -> None:
        with patch("app.chat.get_llm_settings", side_effect=RuntimeError("missing")):
            result = self.assistant.handle("s1", "答案为什么要返回来源？")
        self.assertEqual(result.answer_mode, "retrieval_fallback")
        self.assertIn("返回来源", result.answer)
        self.assertEqual(result.sources[0].source, "faq.txt")

    def test_model_identity_uses_local_system_info_without_document_or_model(self) -> None:
        empty_root = write_commerce_fixture(Path(self.directory.name) / "empty")
        assistant = EcommerceAssistant(
            DocumentStore(empty_root / "documents"),
            CommerceStore(empty_root),
            ConversationMemory(),
        )

        result = assistant.handle("s1", "你是什么大模型？")

        self.assertEqual(result.decision.intent, Intent.SYSTEM_INFO)
        self.assertEqual(result.answer_mode, "system_info")
        self.assertEqual(result.retrieval_mode, "not_applicable")
        self.assertEqual(result.model_runtime_mode, "NO_MODEL_POLICY")
        self.assertIn("DeepSeek deepseek-v4-flash", result.answer)

    def test_unknown_question_without_local_documents_gets_capability_guidance(self) -> None:
        empty_root = write_commerce_fixture(Path(self.directory.name) / "empty-guidance")
        assistant = EcommerceAssistant(
            DocumentStore(empty_root / "documents"),
            CommerceStore(empty_root),
            ConversationMemory(),
        )

        result = assistant.handle("s1", "你好")

        self.assertEqual(result.decision.intent, Intent.KNOWLEDGE_QA)
        self.assertEqual(result.answer_mode, "capability_guidance")
        self.assertEqual(result.degraded_reason, "MISSING_LOCAL_KNOWLEDGE_DOCUMENTS")
        self.assertNotIn("POST /documents", result.answer)

    def test_two_sessions_do_not_share_order_context(self) -> None:
        self.assistant.handle("s1", "查询订单 ORD-10001")
        result = self.assistant.handle("s2", "这个订单到哪了？")
        self.assertNotIn("ORD-10001", result.resolved_question)


if __name__ == "__main__":
    unittest.main()


class _MetricsStub:
    def __init__(self, result: MetricQueryResult) -> None:
        self.result = result

    def execute_question(self, question: str) -> MetricQueryResult:
        return self.result


class _RagStub:
    def __init__(self, result: AuthorizedRagResult) -> None:
        self.result = result

    def search(self, question: str) -> AuthorizedRagResult:
        return self.result


class _ModelComposerStub:
    def __init__(self, text: str) -> None:
        self.text = text

    def compose(self, question: str, bundle: object) -> MixedModelAnswer:
        return MixedModelAnswer(
            text=self.text,
            model_runtime_mode="LOCAL_MODEL_APPROVED",
            model_runtime_ref="public-synthetic-model",
            prompt_contract_version="prompt-mixed-organizer-v1",
        )


class _FailingModelComposer:
    def compose(self, question: str, bundle: object) -> MixedModelAnswer:
        raise MixedModelError("MODEL_UNAVAILABLE:synthetic")


class _ExternalFailingModelComposer:
    def compose(self, question: str, bundle: object) -> MixedModelAnswer:
        raise MixedModelError("EXTERNAL_MODEL_UNAVAILABLE:synthetic")


class _ModelComposerNeverCalled:
    def compose(self, question: str, bundle: object) -> MixedModelAnswer:
        raise AssertionError("缺少授权文档证据时不应调用模型")


class _ExecutionRecorderStub:
    def __init__(self) -> None:
        self.records: list[object] = []

    def record(self, record: object) -> str:
        self.records.append(record)
        return "synthetic-execution-id"
