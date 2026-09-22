# =============================================================================
# QA Core 模块说明：backend/app/chat.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""知识检索后的无 Key 兜底与可选云端模型回答。"""

from __future__ import annotations

import json
import ssl
import time
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import certifi

from app.retrieval import RetrievalOutcome, Retriever, SearchResult
from app.settings import get_llm_settings

_SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())


@dataclass(frozen=True)
class Answer:
    """给用户的回答，以及本次回答使用的文本来源。"""

    text: str
    sources: list[SearchResult]
    mode: str = "cloud_llm"
    retrieval_mode: str = "tfidf_local"
    rerank_applied: bool = False
    degraded_reason: str | None = None


def answer_question(question: str, retriever: Retriever, top_k: int = 3) -> Answer:
    """优先调用已配置云端模型；未配置时返回可追溯的检索式回答。"""
    outcome = retriever.retrieve(question, top_k=top_k)
    sources = outcome.results
    try:
        settings = get_llm_settings()
    except RuntimeError:
        return _retrieval_fallback(outcome)
    body = {
        "model": settings["LLM_MODEL"],
        "temperature": 0.2,
        "messages": [
            {
                "role": "system",
                "content": "你是知识库助手。只能根据用户提供的资料回答。资料没有答案时，请明确说‘资料中没有足够信息’。回答使用简洁中文。",
            },
            {"role": "user", "content": _build_user_message(question, sources)},
        ],
    }
    try:
        response = _post_json(
            str(settings["LLM_BASE_URL"]),
            str(settings["LLM_API_KEY"]),
            body,
            timeout_seconds=float(settings.get("LLM_TIMEOUT_SECONDS", 30.0)),
            max_retries=int(settings.get("LLM_MAX_RETRIES", 1)),
        )
    except RuntimeError:
        return _retrieval_fallback(outcome)
    try:
        text = response["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, AttributeError):
        return _retrieval_fallback(outcome)
    return Answer(
        text=text,
        sources=sources,
        mode="cloud_llm",
        retrieval_mode=outcome.mode,
        rerank_applied=outcome.rerank_applied,
        degraded_reason=outcome.degraded_reason,
    )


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
        text=f"当前未启用或暂时无法使用生成模型，以下是{retrieval_label}到的相关原文：\n{excerpts}",
        sources=matched,
        mode="retrieval_fallback",
        retrieval_mode=outcome.mode,
        rerank_applied=outcome.rerank_applied,
        degraded_reason=outcome.degraded_reason,
    )


def _build_user_message(question: str, sources: list[SearchResult]) -> str:
    material = "\n\n".join(f"资料 {item.position}：{item.text}" for item in sources)
    return f"问题：{question}\n\n可用资料：\n{material}"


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
