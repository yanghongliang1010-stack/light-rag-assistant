"""知识检索后的无 Key 兜底与可选云端模型回答。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.retrieval import SearchResult, TfidfRetriever
from app.settings import get_llm_settings


@dataclass(frozen=True)
class Answer:
    """给用户的回答，以及本次回答使用的文本来源。"""

    text: str
    sources: list[SearchResult]
    mode: str = "cloud_llm"


def answer_question(question: str, retriever: TfidfRetriever, top_k: int = 3) -> Answer:
    """优先调用已配置云端模型；未配置时返回可追溯的检索式回答。"""
    sources = retriever.search(question, top_k=top_k)
    try:
        settings = get_llm_settings()
    except RuntimeError:
        return _retrieval_fallback(sources)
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
    response = _post_json(settings["LLM_BASE_URL"], settings["LLM_API_KEY"], body)
    try:
        text = response["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, AttributeError) as error:
        raise RuntimeError("云端模型返回的格式无法识别。") from error
    return Answer(text=text, sources=sources, mode="cloud_llm")


def _retrieval_fallback(sources: list[SearchResult]) -> Answer:
    """不伪造模型能力：仅摘录有正相关分数的本地原文，并明确模式。"""
    matched = [source for source in sources if source.score > 0][:2]
    if not matched:
        return Answer(text="本地资料中没有足够信息。", sources=[], mode="retrieval_fallback")
    excerpts = "\n".join(f"- {item.text}" for item in matched)
    return Answer(
        text=f"当前未配置云端模型，以下是本地检索到的相关原文：\n{excerpts}",
        sources=matched,
        mode="retrieval_fallback",
    )


def _build_user_message(question: str, sources: list[SearchResult]) -> str:
    material = "\n\n".join(f"资料 {item.position}：{item.text}" for item in sources)
    return f"问题：{question}\n\n可用资料：\n{material}"


def _post_json(url: str, api_key: str, body: dict[str, object]) -> dict[str, object]:
    request = Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"云端模型请求失败（HTTP {error.code}）：{detail}") from error
    except URLError as error:
        raise RuntimeError(f"无法连接云端模型：{error.reason}") from error
