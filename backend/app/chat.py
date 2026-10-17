# =============================================================================
# QA Core 模块说明：backend/app/chat.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""演示资料的检索式回答，以及受控 Provider 共用的 HTTPS 传输。"""

from __future__ import annotations

import json
import ssl
import time
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import certifi

from app.retrieval import RetrievalOutcome, Retriever, SearchResult

_SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())


@dataclass(frozen=True)
class Answer:
    """给用户的回答，以及本次回答使用的文本来源。"""

    text: str
    sources: list[SearchResult]
    mode: str = "retrieval_fallback"
    retrieval_mode: str = "tfidf_local"
    rerank_applied: bool = False
    degraded_reason: str | None = None


def answer_question(question: str, retriever: Retriever, top_k: int = 3) -> Answer:
    """Legacy documents have no formal authorization bundle: never send them to a model.

    Explicitly authorized model organization uses ConfiguredMixedEvidenceComposer,
    with versioned structured facts, source IDs and an executable output guard.
    """
    return _retrieval_fallback(retriever.retrieve(question, top_k=top_k))


def _retrieval_fallback(outcome: RetrievalOutcome) -> Answer:
    """不伪造模型能力：仅摘录有正相关分数的本地原文，并明确模式。"""
    sources = outcome.results
    matched = [source for source in sources if source.score > 0][:2]
    if not matched:
        return Answer(
            text="本地资料中没有足够信息。",
            sources=[],
            mode="retrieval_fallback",
            retrieval_mode=outcome.mode,
            rerank_applied=outcome.rerank_applied,
            degraded_reason=outcome.degraded_reason,
        )
    excerpts = "\n".join(f"- {item.text}" for item in matched)
    retrieval_label = "云端语义检索" if outcome.mode.startswith("cloud_") else "本地检索"
    return Answer(
        text=f"以下是{retrieval_label}到的相关原文：\n{excerpts}",
        sources=matched,
        mode="retrieval_fallback",
        retrieval_mode=outcome.mode,
        rerank_applied=outcome.rerank_applied,
        degraded_reason=outcome.degraded_reason,
    )


def _post_json(
    url: str,
    api_key: str,
    body: dict[str, object],
    *,
    timeout_seconds: float = 30.0,
    max_retries: int = 0,
) -> dict[str, object]:
    """调用兼容模型接口；只重试明确的暂时性读取失败。"""
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    for attempt in range(max_retries + 1):
        try:
            with urlopen(request, timeout=timeout_seconds, context=_SSL_CONTEXT) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            if (error.code == 429 or error.code >= 500) and attempt < max_retries:
                _retry_pause(attempt)
                continue
            raise RuntimeError(f"云端模型请求失败（HTTP {error.code}）。") from error
        except (URLError, TimeoutError, OSError) as error:
            if attempt < max_retries:
                _retry_pause(attempt)
                continue
            raise RuntimeError("无法连接云端模型。") from error
    raise RuntimeError("云端模型请求失败。")


def _retry_pause(attempt: int) -> None:
    time.sleep(min(0.25 * (2**attempt), 1.0))
