# =============================================================================
# QA Core 模块说明：backend/app/ai_metrics.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""RAG、模型与现有向量缓存的进程内低基数指标。"""

from __future__ import annotations

from threading import Lock

CACHE_KINDS = frozenset({"embedding_vector", "query_response"})
MODEL_FAILURE_MODES = frozenset({"local", "external", "other"})


class AiRuntimeMetrics:
    """只记录聚合计数和模型明确回传的 Token，不保存问题、文档或模型文本。"""

    def __init__(self) -> None:
        self._lock = Lock()
        self.reset()

    def reset(self) -> None:
        """重新开始进程内窗口；仅供启动与公开合成测试使用。"""
        with self._lock:
            self._query_count = 0
            self._degraded_response_count = 0
            self._rag_search_count = 0
            self._rag_no_result_count = 0
            self._rag_unavailable_count = 0
            self._model_success_count = 0
            self._model_failure_by_mode = {mode: 0 for mode in MODEL_FAILURE_MODES}
            self._model_not_configured_count = 0
            self._model_usage_reported_count = 0
            self._model_usage_unreported_count = 0
            self._model_prompt_tokens = 0
            self._model_completion_tokens = 0
            self._cache_hits = {kind: 0 for kind in CACHE_KINDS}
            self._cache_misses = {kind: 0 for kind in CACHE_KINDS}

    def record_query_completed(self, *, degraded: bool) -> None:
        with self._lock:
            self._query_count += 1
            self._degraded_response_count += int(degraded)

    def record_rag_result(self, *, has_sources: bool) -> None:
        with self._lock:
            self._rag_search_count += 1
            self._rag_no_result_count += int(not has_sources)

    def record_rag_unavailable(self) -> None:
        with self._lock:
            self._rag_unavailable_count += 1

    def record_model_success(
        self, *, prompt_tokens: int | None, completion_tokens: int | None
    ) -> None:
        if prompt_tokens is not None and prompt_tokens < 0:
            raise ValueError("MODEL_METRIC_TOKEN_COUNT_INVALID")
        if completion_tokens is not None and completion_tokens < 0:
            raise ValueError("MODEL_METRIC_TOKEN_COUNT_INVALID")
        with self._lock:
            self._model_success_count += 1
            if prompt_tokens is None or completion_tokens is None:
                self._model_usage_unreported_count += 1
                return
            self._model_usage_reported_count += 1
            self._model_prompt_tokens += prompt_tokens
            self._model_completion_tokens += completion_tokens

    def record_model_failure(self, *, mode: str) -> None:
        if mode not in MODEL_FAILURE_MODES:
            raise ValueError("MODEL_METRIC_FAILURE_MODE_NOT_ALLOWED")
        with self._lock:
            self._model_failure_by_mode[mode] += 1

    def record_model_not_configured(self) -> None:
        with self._lock:
            self._model_not_configured_count += 1

    def record_cache_access(self, *, cache_kind: str, hit: bool) -> None:
        if cache_kind not in CACHE_KINDS:
            raise ValueError("CACHE_METRIC_KIND_NOT_ALLOWED")
        with self._lock:
            target = self._cache_hits if hit else self._cache_misses
            target[cache_kind] += 1

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            model_failure_count = sum(self._model_failure_by_mode.values())
            cache_hits = sum(self._cache_hits.values())
            cache_misses = sum(self._cache_misses.values())
            cache_access_count = cache_hits + cache_misses
            return {
                "query_count": self._query_count,
                "degraded_response_count": self._degraded_response_count,
                "degraded_response_rate": _rate(self._degraded_response_count, self._query_count),
                "rag_search_count": self._rag_search_count,
                "rag_no_result_count": self._rag_no_result_count,
                "rag_no_result_rate": _rate(self._rag_no_result_count, self._rag_search_count),
                "rag_unavailable_count": self._rag_unavailable_count,
                "model_success_count": self._model_success_count,
                "model_failure_count": model_failure_count,
                "model_failure_by_mode": dict(sorted(self._model_failure_by_mode.items())),
                "model_not_configured_count": self._model_not_configured_count,
                "model_usage_reported_count": self._model_usage_reported_count,
                "model_usage_unreported_count": self._model_usage_unreported_count,
                "model_prompt_tokens": self._model_prompt_tokens,
                "model_completion_tokens": self._model_completion_tokens,
                "cache_hits": cache_hits,
                "cache_misses": cache_misses,
                "cache_hit_rate": _rate(cache_hits, cache_access_count),
                "cache_by_kind": {
                    kind: {"hits": self._cache_hits[kind], "misses": self._cache_misses[kind]}
                    for kind in sorted(CACHE_KINDS)
                },
            }


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


ai_runtime_metrics = AiRuntimeMetrics()
