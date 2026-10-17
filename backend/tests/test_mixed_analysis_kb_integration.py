# =============================================================================
# QA Core 模块说明：backend/tests/test_mixed_analysis_kb_integration.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""混合分析 + 持久化授权知识库的公开合成集成回归。

结构化事实侧使用固定受控替身（确定性服务与真实导入已另有回归覆盖），
授权检索侧使用真实 DatabaseAuthorizedRagService（临时 SQLite 已发布版本），
模型组织侧使用无网络 MockProvider 替身；本测试证明：模型只有在
"结构化事实 + 已发布授权证据"双齐备后才被调用，模型失败时只降级到
本地证据、不补造经营结论。
"""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from app import (  # noqa: F401 - register FK targets for isolated execution
    execution_records,
    import_models,
)
from app.auth_bootstrap import metadata
from app.knowledge_store import (
    DatabaseAuthorizedRagService,
    KnowledgeBasePublisher,
    KnowledgeDocumentInput,
)
from app.llm_provider import (
    LLMProviderResponse,
    LLMProviderUnavailable,
    MockProvider,
)
from app.mixed_analysis import (
    ConfiguredMixedEvidenceComposer,
    MixedAnalysisService,
    MixedModelError,
    render_evidence_only_bundle,
)
from app.structured_metrics import (
    MetricName,
    MetricQueryPlan,
    MetricQueryResult,
)
from sqlalchemy import create_engine

KB_VERSION_KEY = "kb-mixed-policy-v1"
KB_DOCUMENT_NAME = "after-sales-policy-synthetic-v1"
KB_DOCUMENT_TEXT = (
    "公开合成售后政策：商品签收后七天内可以申请无理由退货；"
    "退款按原支付渠道退回，申请前需要人工核验订单状态。"
)


class _MetricsStub:
    """固定公开合成结构化事实，不执行任何查询。"""

    def __init__(self, result: MetricQueryResult) -> None:
        self.result = result

    def execute_question(self, question: str) -> MetricQueryResult:
        del question
        return self.result


class MixedAnalysisKbIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.engine = create_engine(f"sqlite:///{Path(self.directory.name) / 'mixed.sqlite3'}")
        metadata.create_all(self.engine)
        self.publisher = KnowledgeBasePublisher(self.engine)
        self.publication = self.publisher.publish(
            version_key=KB_VERSION_KEY,
            documents=(
                KnowledgeDocumentInput(
                    source_name=KB_DOCUMENT_NAME,
                    document_kind="POLICY",
                    text=KB_DOCUMENT_TEXT,
                    authorization_scope_ref="public-synthetic-acceptance-v1",
                ),
            ),
            now=datetime(2026, 8, 25, tzinfo=UTC),
        )
        metric_result = MetricQueryResult(
            plan=MetricQueryPlan(
                metric=MetricName.SALES_AMOUNT,
                business_dates=(date(2026, 1, 14), date(2026, 1, 15)),
                source_system="public-synthetic",
            ),
            data_version_id="data-public-synthetic-id",
            data_version_key="data-public-synthetic-v1",
            values_by_date=(
                (date(2026, 1, 14), Decimal("190")),
                (date(2026, 1, 15), Decimal("135")),
            ),
        )
        self.rag = DatabaseAuthorizedRagService(self.engine)
        self.service = MixedAnalysisService(_MetricsStub(metric_result), self.rag)
        self.composer = ConfiguredMixedEvidenceComposer()

    def tearDown(self) -> None:
        self.engine.dispose()
        self.directory.cleanup()

    def test_model_composer_called_only_after_persisted_authorized_evidence(self) -> None:
        bundle = self.service.prepare("退货政策是什么")
        self.assertEqual(bundle.metric_result.evidence.metric, MetricName.SALES_AMOUNT)
        self.assertEqual(bundle.rag_result.evidence.knowledge_base_version_key, KB_VERSION_KEY)
        self.assertEqual(
            bundle.rag_result.evidence.knowledge_base_version_id,
            self.publication.knowledge_base_version_id,
        )
        self.assertEqual(bundle.rag_result.sources[0].source, KB_DOCUMENT_NAME)

        mock_provider = MockProvider(
            LLMProviderResponse(
                text=json.dumps(
                    {
                        "structured_facts": [
                            {"business_date": "2026-01-14", "value": "190.00"},
                            {"business_date": "2026-01-15", "value": "135.00"},
                        ],
                        "document_quotes": [
                            {
                                "source_id": bundle.rag_result.sources[0].document_version_id,
                                "quote": KB_DOCUMENT_TEXT,
                            }
                        ],
                        "limitations": ["当前结果不是实时数据。"],
                    },
                    ensure_ascii=False,
                ),
                runtime_mode="LOCAL_MODEL_APPROVED",
                runtime_ref="mock-local-v1",
                prompt_tokens=10,
                completion_tokens=5,
            )
        )
        with patch("app.mixed_analysis.configured_llm_provider", return_value=mock_provider):
            answer = self.composer.compose("退货政策是什么", bundle)

        self.assertIn("2026-01-14 190.00", answer.text)
        self.assertIn("2026-01-15 135.00", answer.text)
        self.assertIn(KB_DOCUMENT_TEXT, answer.text)
        self.assertNotIn("325.00", answer.text)
        self.assertEqual(answer.model_runtime_mode, "LOCAL_MODEL_APPROVED")
        self.assertEqual(answer.model_runtime_ref, "mock-local-v1")
        self.assertEqual(
            answer.prompt_contract_version,
            ConfiguredMixedEvidenceComposer.prompt_contract.version,
        )
        self.assertIn(KB_VERSION_KEY, mock_provider.requests[0].user_message)

    def test_model_computed_total_without_a_controlled_fact_is_rejected(self) -> None:
        bundle = self.service.prepare("退货政策是什么")
        provider = MockProvider(
            LLMProviderResponse(
                text=json.dumps(
                    {
                        "structured_facts": [
                            {"business_date": "2026-01-14", "value": "325.00"},
                            {"business_date": "2026-01-15", "value": "135.00"},
                        ],
                        "document_quotes": [
                            {
                                "source_id": bundle.rag_result.sources[0].document_version_id,
                                "quote": KB_DOCUMENT_TEXT,
                            }
                        ],
                        "limitations": ["当前结果不是实时数据。"],
                    },
                    ensure_ascii=False,
                ),
                runtime_mode="LOCAL_MODEL_APPROVED",
                runtime_ref="mock-local-v2",
            )
        )
        with patch("app.mixed_analysis.configured_llm_provider", return_value=provider):
            with self.assertRaisesRegex(MixedModelError, "MIXED_OUTPUT_FACTS_UNSUPPORTED"):
                self.composer.compose("退货政策是什么", bundle)
        self.assertIn("190.00", render_evidence_only_bundle(bundle))

    def test_model_failure_degrades_to_local_evidence_without_conclusion(self) -> None:
        bundle = self.service.prepare("退货政策是什么")

        class _FailingProvider:
            def chat(self, request):  # noqa: ANN001 - 最小替身签名
                del request
                raise LLMProviderUnavailable("LOCAL_MODEL_APPROVED", "MODEL_RESPONSE_UNAVAILABLE")

        with patch("app.mixed_analysis.configured_llm_provider", return_value=_FailingProvider()):
            with self.assertRaisesRegex(MixedModelError, "LOCAL_MODEL_UNAVAILABLE"):
                self.composer.compose("退货政策是什么", bundle)
        degraded = render_evidence_only_bundle(bundle)
        self.assertIn("结构化事实", degraded)
        self.assertIn("授权文档证据", degraded)
        self.assertIn("未生成经营结论", degraded)


if __name__ == "__main__":
    unittest.main()
