# =============================================================================
# QA Core 模块说明：backend/tests/test_ai_metrics.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import unittest

from app.ai_metrics import AiRuntimeMetrics


class AiRuntimeMetricsTests(unittest.TestCase):
    def test_snapshot_aggregates_rag_degradation_model_tokens_and_embedding_cache(self) -> None:
        metrics = AiRuntimeMetrics()
        metrics.record_query_completed(degraded=False)
        metrics.record_query_completed(degraded=True)
        metrics.record_rag_result(has_sources=True)
        metrics.record_rag_result(has_sources=False)
        metrics.record_rag_unavailable()
        metrics.record_model_success(prompt_tokens=11, completion_tokens=7)
        metrics.record_model_success(prompt_tokens=None, completion_tokens=None)
        metrics.record_model_failure(mode="external")
        metrics.record_model_not_configured()
        metrics.record_cache_access(cache_kind="embedding_vector", hit=True)
        metrics.record_cache_access(cache_kind="embedding_vector", hit=False)

        snapshot = metrics.snapshot()

        self.assertEqual(snapshot["query_count"], 2)
        self.assertEqual(snapshot["degraded_response_rate"], 0.5)
        self.assertEqual(snapshot["rag_no_result_rate"], 0.5)
        self.assertEqual(snapshot["rag_unavailable_count"], 1)
        self.assertEqual(snapshot["model_failure_count"], 1)
        self.assertEqual(snapshot["model_not_configured_count"], 1)
        self.assertEqual(snapshot["model_prompt_tokens"], 11)
        self.assertEqual(snapshot["model_completion_tokens"], 7)
        self.assertEqual(snapshot["model_usage_unreported_count"], 1)
        self.assertEqual(snapshot["cache_hit_rate"], 0.5)
        self.assertEqual(
            snapshot["cache_by_kind"],
            {
                "embedding_vector": {"hits": 1, "misses": 1},
                "query_response": {"hits": 0, "misses": 0},
            },
        )

    def test_metrics_reject_unknown_cache_and_model_failure_categories(self) -> None:
        metrics = AiRuntimeMetrics()

        with self.assertRaisesRegex(ValueError, "CACHE_METRIC_KIND_NOT_ALLOWED"):
            metrics.record_cache_access(cache_kind="redis", hit=True)
        with self.assertRaisesRegex(ValueError, "MODEL_METRIC_FAILURE_MODE_NOT_ALLOWED"):
            metrics.record_model_failure(mode="provider-name")
