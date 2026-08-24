"""混合问题的证据编排与受控模型组织。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Protocol

from app.authorized_rag import AuthorizedRagError, AuthorizedRagResult, AuthorizedRagService
from app.chat import _post_json
from app.prompt_contracts import MIXED_ORGANIZER_V1, build_mixed_organizer_context
from app.settings import get_mixed_model_settings
from app.structured_metrics import (
    ControlledMetricQueryService,
    MetricQueryResult,
    StructuredMetricError,
    render_metric_query_result,
)


class MixedAnalysisError(ValueError):
    """任一必要证据无法取得时，不产生未经证实的混合结论。"""


class MixedModelError(RuntimeError):
    """模型未配置、不可用或返回了不可用内容。"""


@dataclass(frozen=True)
class MixedEvidenceBundle:
    metric_result: MetricQueryResult
    rag_result: AuthorizedRagResult


@dataclass(frozen=True)
class MixedModelAnswer:
    text: str
    model_runtime_mode: str
    model_runtime_ref: str
    prompt_contract_version: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class MixedEvidenceComposer(Protocol):
    """只能组织固定双证据；不拥有查询或检索权限。"""

    def compose(self, question: str, bundle: MixedEvidenceBundle) -> MixedModelAnswer: ...


class ConfiguredMixedEvidenceComposer:
    """调用经明确配置的本地或外部 OpenAI 兼容模型。"""

    prompt_contract = MIXED_ORGANIZER_V1

    def compose(self, question: str, bundle: MixedEvidenceBundle) -> MixedModelAnswer:
        try:
            settings = get_mixed_model_settings()
        except RuntimeError as error:
            raise MixedModelError(f"MODEL_NOT_CONFIGURED:{error}") from error
        body = {
            "model": settings["LLM_MODEL"],
            "temperature": 0,
            "messages": [
                {"role": "system", "content": _system_instruction()},
                {"role": "user", "content": _build_evidence_message(question, bundle)},
            ],
        }
        try:
            response = _post_json(
                str(settings["LLM_BASE_URL"]),
                str(settings["LLM_API_KEY"]),
                body,
                timeout_seconds=_model_timeout_seconds(settings),
                max_retries=_model_max_retries(settings),
            )
            text = response["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, AttributeError, RuntimeError) as error:
            raise _model_unavailable_error(settings, "无法取得模型组织结果。") from error
        if not text:
            raise _model_unavailable_error(settings, "模型返回为空。")
        prompt_tokens, completion_tokens = _usage_tokens(response)
        return MixedModelAnswer(
            text=text,
            model_runtime_mode=settings["MODEL_RUNTIME_MODE"],
            model_runtime_ref=settings["LLM_MODEL"],
            prompt_contract_version=self.prompt_contract.version,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )


class MixedAnalysisService:
    """固定先算结构化事实，再检索授权文档，最后可交给模型组织。"""

    def __init__(
        self,
        structured_metrics: ControlledMetricQueryService,
        authorized_rag: AuthorizedRagService,
    ) -> None:
        self.structured_metrics = structured_metrics
        self.authorized_rag = authorized_rag

    def prepare(self, question: str) -> MixedEvidenceBundle:
        try:
            metric_result = self.structured_metrics.execute_question(question)
        except StructuredMetricError as error:
            raise MixedAnalysisError(f"STRUCTURED_EVIDENCE_UNAVAILABLE:{error}") from error
        try:
            rag_result = self.authorized_rag.search(question)
        except AuthorizedRagError as error:
            raise MixedAnalysisError(f"RAG_EVIDENCE_UNAVAILABLE:{error}") from error
        if not rag_result.sources:
            raise MixedAnalysisError("RAG_EVIDENCE_EMPTY")
        return MixedEvidenceBundle(metric_result=metric_result, rag_result=rag_result)


def render_evidence_only_bundle(bundle: MixedEvidenceBundle) -> str:
    """在模型禁用时分层展示证据，不生成经营判断或建议。"""
    return (
        "已按固定顺序取得两类证据；模型未启用或不可用，未生成经营结论。\n"
        "【结构化事实】\n"
        + render_metric_query_result(bundle.metric_result)
        + "\n【授权文档证据】\n"
        + bundle.rag_result.text
    )


def render_external_model_fallback(bundle: MixedEvidenceBundle) -> str:
    """云端模型异常时，只展示已先行取得的本地可验证证据。"""
    return (
        "云端模型暂时不可用；已降级为本地结构化结果和授权文档检索证据，"
        "未生成额外经营结论。\n"
        "【结构化事实】\n"
        + render_metric_query_result(bundle.metric_result)
        + "\n【授权文档证据（本地检索）】\n"
        + bundle.rag_result.text
    )


def _model_unavailable_error(
    settings: Mapping[str, str | float | int], detail: str
) -> MixedModelError:
    """不泄漏提供商细节，并区分外部云端与已批准本地模型的失败。"""
    prefix = (
        "EXTERNAL_MODEL_UNAVAILABLE"
        if settings["MODEL_RUNTIME_MODE"] == "EXTERNAL_MODEL_APPROVED"
        else "LOCAL_MODEL_UNAVAILABLE"
    )
    return MixedModelError(f"{prefix}:{detail}")


def _model_timeout_seconds(settings: Mapping[str, str | float | int]) -> float:
    return float(settings.get("LLM_TIMEOUT_SECONDS", 30.0))


def _model_max_retries(settings: Mapping[str, str | float | int]) -> int:
    return int(settings.get("LLM_MAX_RETRIES", 1))


def _usage_tokens(response: dict[str, object]) -> tuple[int | None, int | None]:
    """只接受模型响应明确提供的标准 Token 数，不做估算或保存响应正文。"""
    usage = response.get("usage")
    if not isinstance(usage, dict):
        return None, None
    prompt_tokens = usage.get("prompt_tokens")
    completion_tokens = usage.get("completion_tokens")
    if not _is_nonnegative_int(prompt_tokens) or not _is_nonnegative_int(completion_tokens):
        return None, None
    return prompt_tokens, completion_tokens


def _is_nonnegative_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _system_instruction() -> str:
    return ConfiguredMixedEvidenceComposer.prompt_contract.system_instruction


def _build_evidence_message(question: str, bundle: MixedEvidenceBundle) -> str:
    rag_evidence = bundle.rag_result.evidence
    return build_mixed_organizer_context(
        question=question,
        structured_evidence=render_metric_query_result(bundle.metric_result),
        document_evidence=bundle.rag_result.text,
        knowledge_base_version=rag_evidence.knowledge_base_version_key,
        knowledge_base_id=rag_evidence.knowledge_base_version_id,
        retrieval_contract_version=rag_evidence.retrieval_contract_version,
    )
