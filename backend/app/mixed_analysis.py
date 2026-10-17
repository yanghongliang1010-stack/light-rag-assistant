# =============================================================================
# QA Core 模块说明：backend/app/mixed_analysis.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""混合问题的证据编排与受控模型组织。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.agent_guards import EvidenceGuard, MixedOrganizerOutputGuard
from app.authorized_rag import AuthorizedRagError, AuthorizedRagResult, AuthorizedRagService
from app.llm_provider import (
    LLMProviderConfigurationError,
    LLMProviderRequest,
    LLMProviderUnavailable,
    configured_llm_provider,
)
from app.prompt_contracts import MIXED_ORGANIZER_V2, build_mixed_organizer_context
from app.structured_metrics import (
    ControlledMetricQueryService,
    MetricQueryResult,
    StructuredMetricError,
    _format_metric_value,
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

    prompt_contract = MIXED_ORGANIZER_V2

    def compose(self, question: str, bundle: MixedEvidenceBundle) -> MixedModelAnswer:
        if not EvidenceGuard._metric_valid(bundle.metric_result) or not EvidenceGuard._rag_valid(
            bundle.rag_result
        ):
            raise MixedModelError("MIXED_OUTPUT_EVIDENCE_INCOMPLETE")
        try:
            provider = configured_llm_provider()
        except LLMProviderConfigurationError as error:
            raise MixedModelError("MODEL_NOT_CONFIGURED") from error
        try:
            response = provider.chat(
                LLMProviderRequest(
                    system_instruction=_system_instruction(),
                    user_message=_build_evidence_message(question, bundle),
                )
            )
        except LLMProviderUnavailable as error:
            prefix = (
                "EXTERNAL_MODEL_UNAVAILABLE"
                if error.runtime_mode == "EXTERNAL_MODEL_APPROVED"
                else "LOCAL_MODEL_UNAVAILABLE"
            )
            raise MixedModelError(f"{prefix}:{error}") from error
        verdict, payload = MixedOrganizerOutputGuard().validate(response.text, bundle)
        if not verdict.passed or payload is None:
            raise MixedModelError(verdict.reason_code or "MIXED_OUTPUT_INVALID")
        text = render_guarded_mixed_output(bundle, payload)
        if len(text) > 10_000:
            raise MixedModelError("MIXED_OUTPUT_TOO_LARGE")
        return MixedModelAnswer(
            text=text,
            model_runtime_mode=response.runtime_mode,
            model_runtime_ref=response.runtime_ref,
            prompt_contract_version=self.prompt_contract.version,
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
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
        organization_data=mixed_organizer_evidence(bundle),
    )


def mixed_organizer_evidence(bundle: MixedEvidenceBundle) -> dict[str, object]:
    """The same source/date binding contract used by the prompt and output guard."""
    metric = bundle.metric_result
    return {
        "structured_facts": [
            {
                "business_date": day.isoformat(),
                "value": _format_metric_value(metric.plan.metric, value, metric.currency),
            }
            for day, value in metric.values_by_date
        ],
        "document_sources": [
            {
                "source_id": source.document_version_id,
                "source_name": source.source,
                "text": source.text,
            }
            for source in bundle.rag_result.sources
        ],
    }


def render_guarded_mixed_output(bundle: MixedEvidenceBundle, payload: dict[str, object]) -> str:
    """Only called after validation; numbers and labels are rendered by local code."""
    references = {source.document_version_id: source for source in bundle.rag_result.sources}
    quotes = "\n".join(
        f"- {item['quote']}（来源：{references[item['source_id']].source}；文档版本：{item['source_id']}）"
        for item in payload["document_quotes"]
    )
    evidence = bundle.rag_result.evidence
    return (
        "【结构化事实】\n"
        + render_metric_query_result(bundle.metric_result)
        + "\n【文档依据】\n"
        + quotes
        + f"\n知识库版本：{evidence.knowledge_base_version_key}（{evidence.knowledge_base_version_id}）。"
        + "\n【限制】\n"
        + "\n".join(payload["limitations"])
    )
