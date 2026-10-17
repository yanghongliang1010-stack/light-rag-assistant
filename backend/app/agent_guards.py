# =============================================================================
# QA Core 模块说明：backend/app/agent_guards.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""多 Agent 证据与输出守卫的可执行、无正文策略。

守卫在内存中检查受控结果、来源凭证与候选输出中的可核验断言；不读取
模型思维链，不保存问题、Prompt、候选正文或业务原始明细。稳定原因码
用于阻断不受证据支持的输出，并由调用方保留已经取得的证据。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Iterable

from app.agent_skill_registry import AgentSkillRuntimeRule, runtime_rules_enforceable
from app.multi_agent_control_plane import Intent

if TYPE_CHECKING:
    from app.mixed_analysis import MixedEvidenceBundle
    from app.multi_agent_engine import StepArtifact
    from app.service import AssistantResult


GUARD_CONTRACT_VERSION = "agent-evidence-output-guard-v2"


@dataclass(frozen=True)
class GuardVerdict:
    passed: bool
    reason_code: str | None = None


class MixedOrganizerOutputGuard:
    """Validate extractive claims; free-form model prose is never treated as evidence."""

    def evaluate(self, text: object, bundle: "MixedEvidenceBundle") -> GuardVerdict:
        verdict, _ = self.validate(text, bundle)
        return verdict

    def evaluate_rendered(self, text: str, bundle: "MixedEvidenceBundle") -> GuardVerdict:
        """Verify local rendering as well, so a custom graph composer cannot bypass claims."""
        from app.mixed_analysis import mixed_organizer_evidence, render_guarded_mixed_output
        from app.structured_metrics import render_metric_query_result

        first, docs, limits = "【结构化事实】\n", "\n【文档依据】\n", "\n【限制】\n"
        if not text.startswith(first) or text.count(docs) != 1 or text.count(limits) != 1:
            return GuardVerdict(False, "OUTPUT_GUARD_MIXED_TEXT_UNSUPPORTED")
        facts, rest = text[len(first) :].split(docs, 1)
        doc_text, limit_text = rest.split(limits, 1)
        if facts != render_metric_query_result(bundle.metric_result):
            return GuardVerdict(False, "OUTPUT_GUARD_FACTS_UNSUPPORTED")
        evidence = bundle.rag_result.evidence
        suffix = f"\n知识库版本：{evidence.knowledge_base_version_key}（{evidence.knowledge_base_version_id}）。"
        if not doc_text.endswith(suffix):
            return GuardVerdict(False, "OUTPUT_GUARD_SOURCE_UNSUPPORTED")
        quotes = []
        for match in re.finditer(
            r"(?:^|\n)- (.*?)（来源：(.*?)；文档版本：(.*?)）(?=\n- |$)",
            doc_text[: -len(suffix)],
            flags=re.DOTALL,
        ):
            quote, source_name, source_id = match.groups()
            if not any(
                item.document_version_id == source_id and item.source == source_name
                for item in bundle.rag_result.sources
            ):
                return GuardVerdict(False, "OUTPUT_GUARD_SOURCE_UNSUPPORTED")
            quotes.append({"source_id": source_id, "quote": quote})
        payload = {
            "structured_facts": mixed_organizer_evidence(bundle)["structured_facts"],
            "document_quotes": quotes,
            "limitations": limit_text.splitlines(),
        }
        verdict, _ = self.validate(json.dumps(payload, ensure_ascii=False), bundle)
        if not verdict.passed or render_guarded_mixed_output(bundle, payload) != text:
            return GuardVerdict(False, verdict.reason_code or "OUTPUT_GUARD_MIXED_TEXT_UNSUPPORTED")
        return GuardVerdict(True)

    def validate(
        self, text: object, bundle: "MixedEvidenceBundle"
    ) -> tuple[GuardVerdict, dict[str, object] | None]:
        from app.prompt_contracts import MIXED_ORGANIZER_LIMITATIONS
        from app.structured_metrics import _format_metric_value

        def reject(reason: str):
            return GuardVerdict(False, reason), None

        if not isinstance(text, str) or not text.strip() or len(text) > 10_000:
            return reject("MIXED_OUTPUT_FORMAT_INVALID")
        try:
            payload = json.loads(text, object_pairs_hook=_unique_json_object)
        except (ValueError, TypeError, RecursionError):
            return reject("MIXED_OUTPUT_FORMAT_INVALID")
        if not isinstance(payload, dict) or set(payload) != {
            "structured_facts",
            "document_quotes",
            "limitations",
        }:
            return reject("MIXED_OUTPUT_SCHEMA_INVALID")
        facts, quotes, limits = (
            payload["structured_facts"],
            payload["document_quotes"],
            payload["limitations"],
        )
        if not all(isinstance(items, list) for items in (facts, quotes, limits)):
            return reject("MIXED_OUTPUT_SCHEMA_INVALID")
        if not EvidenceGuard._metric_valid(bundle.metric_result) or not EvidenceGuard._rag_valid(
            bundle.rag_result
        ):
            return reject("MIXED_OUTPUT_EVIDENCE_INCOMPLETE")
        metric = bundle.metric_result
        expected = {
            day.isoformat(): _format_metric_value(metric.plan.metric, value, metric.currency)
            for day, value in metric.values_by_date
        }
        if set(expected) != {day.isoformat() for day in metric.plan.business_dates} or len(
            facts
        ) != len(expected):
            return reject("MIXED_OUTPUT_FACTS_INCOMPLETE")
        received = {}
        for fact in facts:
            if not isinstance(fact, dict) or set(fact) != {"business_date", "value"}:
                return reject("MIXED_OUTPUT_SCHEMA_INVALID")
            day, value = fact["business_date"], fact["value"]
            if not isinstance(day, str) or not isinstance(value, str) or day in received:
                return reject("MIXED_OUTPUT_FACTS_UNSUPPORTED")
            received[day] = value
        if received != expected:
            return reject("MIXED_OUTPUT_FACTS_UNSUPPORTED")
        if not quotes or len(quotes) > 20:
            return reject("MIXED_OUTPUT_QUOTES_INCOMPLETE")
        quoted = set()
        for quote in quotes:
            if not isinstance(quote, dict) or set(quote) != {"source_id", "quote"}:
                return reject("MIXED_OUTPUT_SCHEMA_INVALID")
            source_id, excerpt = quote["source_id"], quote["quote"]
            if not isinstance(source_id, str) or not isinstance(excerpt, str):
                return reject("MIXED_OUTPUT_SCHEMA_INVALID")
            sources = [
                item
                for item in bundle.rag_result.sources
                if item.document_version_id == source_id and source_id
            ]
            if not sources:
                return reject("MIXED_OUTPUT_SOURCE_UNSUPPORTED")
            if (source_id, excerpt) in quoted or not any(
                _complete_document_quote(excerpt, item.text) for item in sources
            ):
                return reject("MIXED_OUTPUT_QUOTE_UNSUPPORTED")
            quoted.add((source_id, excerpt))
        if (
            not limits
            or len(limits) != len(set(item for item in limits if isinstance(item, str)))
            or not all(
                isinstance(item, str) and item in MIXED_ORGANIZER_LIMITATIONS for item in limits
            )
            or MIXED_ORGANIZER_LIMITATIONS[0] not in limits
        ):
            return reject("MIXED_OUTPUT_LIMITATION_UNSUPPORTED")
        return GuardVerdict(True), payload


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("DUPLICATE_JSON_FIELD")
        result[key] = value
    return result


def _complete_document_quote(quote: str, source: str) -> bool:
    """Require literal, sentence-bound excerpts so qualifiers cannot be clipped."""
    if len(quote.strip()) < 6 or quote not in source:
        return False
    sentences = [
        match
        for match in re.finditer(r".+?(?:[。！？!?]|(?<!\d)\.(?!\d)|$)", source, flags=re.DOTALL)
        if match.group().strip()
    ]
    starts = {match.start() for match in sentences}
    ends = {match.end() for match in sentences}
    starts.update(
        match.start() + len(match.group()) - len(match.group().lstrip()) for match in sentences
    )
    ends.update(
        match.end() - len(match.group()) + len(match.group().rstrip()) for match in sentences
    )
    start = source.find(quote)
    while start >= 0:
        if start in starts and start + len(quote) in ends:
            return True
        start = source.find(quote, start + 1)
    return False


class EvidenceGuard:
    """校验证据完整性、版本和来源；意图决定最小证据类型。"""

    def evaluate(
        self,
        *,
        intent: Intent,
        artifacts: Iterable["StepArtifact"],
        runtime_rules: Iterable[AgentSkillRuntimeRule] | None = None,
    ) -> GuardVerdict:
        if runtime_rules is not None and not runtime_rules_enforceable(
            "evidence-guard", runtime_rules
        ):
            return GuardVerdict(False, "EVIDENCE_GUARD_SKILL_RULES_INVALID")
        artifacts = tuple(artifacts)
        metrics = tuple(item.metric_result for item in artifacts if item.metric_result is not None)
        rags = tuple(item.rag_result for item in artifacts if item.rag_result is not None)
        snapshots = tuple(
            item.snapshot_result for item in artifacts if item.snapshot_result is not None
        )
        if self._has_conflicting_metrics(metrics):
            return GuardVerdict(False, "EVIDENCE_GUARD_METRIC_CONFLICT")
        if self._has_conflicting_rags(rags):
            return GuardVerdict(False, "EVIDENCE_GUARD_RAG_CONFLICT")
        if self._has_conflicting_snapshots(snapshots):
            return GuardVerdict(False, "EVIDENCE_GUARD_SNAPSHOT_CONFLICT")
        metric = metrics[0] if metrics else None
        rag = rags[0] if rags else None
        snapshot = snapshots[0] if snapshots else None

        if intent is Intent.MIXED_ANALYSIS:
            if not self._metric_valid(metric) or not self._rag_valid(rag):
                return GuardVerdict(False, "EVIDENCE_GUARD_MIXED_INCOMPLETE")
            return GuardVerdict(True)
        if intent in {
            Intent.STRUCTURED_METRIC,
            Intent.FINANCE_METRIC,
            Intent.CRM_METRIC,
            Intent.TREND_METRIC,
        }:
            return (
                GuardVerdict(True)
                if self._metric_valid(metric)
                else GuardVerdict(False, "EVIDENCE_GUARD_METRIC_INVALID")
            )
        if intent is Intent.RAG_DOCUMENT:
            return (
                GuardVerdict(True)
                if self._rag_valid(rag)
                else GuardVerdict(False, "EVIDENCE_GUARD_RAG_INVALID")
            )
        if intent in {Intent.EXPENSE_QUERY, Intent.LEAD_QUERY, Intent.REFUND_QUERY}:
            return (
                GuardVerdict(True)
                if self._snapshot_valid(snapshot)
                else GuardVerdict(False, "EVIDENCE_GUARD_SNAPSHOT_INVALID")
            )
        # 未由固定图受理的路由不应在这里被宽松放行；调用方会回退既有受控链。
        return GuardVerdict(False, "EVIDENCE_GUARD_INTENT_UNSUPPORTED")

    @staticmethod
    def _metric_valid(metric: object | None) -> bool:
        if metric is None:
            return False
        evidence = getattr(metric, "evidence", None)
        return bool(
            evidence
            and getattr(evidence, "data_version_key", "")
            and getattr(evidence, "source_system", "")
            and getattr(evidence, "business_dates", ())
        )

    @staticmethod
    def _has_conflicting_metrics(metrics: tuple[object, ...]) -> bool:
        """同一 fan-in 不接受来自不同系统/版本的指标事实。"""
        references = {
            (
                getattr(getattr(metric, "evidence", None), "source_system", ""),
                getattr(getattr(metric, "evidence", None), "data_version_id", ""),
                getattr(getattr(metric, "evidence", None), "data_version_key", ""),
            )
            for metric in metrics
        }
        return len(references) > 1

    @staticmethod
    def _rag_valid(rag: object | None) -> bool:
        if rag is None:
            return False
        evidence = getattr(rag, "evidence", None)
        return bool(
            getattr(rag, "sources", ())
            and evidence
            and getattr(evidence, "knowledge_base_version_key", "")
            and getattr(evidence, "knowledge_base_version_id", "")
            and getattr(evidence, "retrieval_contract_version", "")
        )

    @staticmethod
    def _has_conflicting_rags(rags: tuple[object, ...]) -> bool:
        """同一 fan-in 的文档证据必须属于同一发布知识库与检索合同。"""
        references = {
            (
                getattr(getattr(rag, "evidence", None), "knowledge_base_version_id", ""),
                getattr(getattr(rag, "evidence", None), "knowledge_base_version_key", ""),
                getattr(getattr(rag, "evidence", None), "retrieval_contract_version", ""),
            )
            for rag in rags
        }
        return len(references) > 1

    @staticmethod
    def _snapshot_valid(snapshot: object | None) -> bool:
        return bool(
            snapshot
            and getattr(snapshot, "data_version_key", "")
            and getattr(snapshot, "data_version_id", "")
            and getattr(snapshot, "source_system", "")
            and getattr(snapshot, "labeled_values", ())
        )

    @staticmethod
    def _has_conflicting_snapshots(snapshots: tuple[object, ...]) -> bool:
        """同一 fan-in 不混用不同系统或不同数据版本的单据快照。"""
        references = {
            (
                getattr(snapshot, "source_system", ""),
                getattr(snapshot, "data_version_id", ""),
                getattr(snapshot, "data_version_key", ""),
            )
            for snapshot in snapshots
        }
        return len(references) > 1


class OutputGuard:
    """校验最终答案与已通过的证据合同绑定，阻止无凭证输出。"""

    def __init__(self, evidence_guard: EvidenceGuard | None = None) -> None:
        self._evidence_guard = evidence_guard or EvidenceGuard()

    def evaluate(
        self,
        *,
        intent: Intent,
        result: "AssistantResult",
        artifacts: Iterable["StepArtifact"],
        runtime_rules: Iterable[AgentSkillRuntimeRule] | None = None,
    ) -> GuardVerdict:
        if runtime_rules is not None and not runtime_rules_enforceable(
            "output-guard", runtime_rules
        ):
            return GuardVerdict(False, "OUTPUT_GUARD_SKILL_RULES_INVALID")
        if (
            not isinstance(result.answer, str)
            or not result.answer.strip()
            or len(result.answer) > 10_000
        ):
            return GuardVerdict(False, "OUTPUT_GUARD_ANSWER_CONTRACT_INVALID")
        artifacts = tuple(artifacts)
        evidence = self._evidence_guard.evaluate(intent=intent, artifacts=artifacts)
        if not evidence.passed:
            return GuardVerdict(False, evidence.reason_code)

        if (
            intent
            in {
                Intent.STRUCTURED_METRIC,
                Intent.FINANCE_METRIC,
                Intent.CRM_METRIC,
                Intent.TREND_METRIC,
            }
            and result.metric_evidence is None
        ):
            return GuardVerdict(False, "OUTPUT_GUARD_METRIC_EVIDENCE_MISSING")
        if intent is Intent.RAG_DOCUMENT and (result.rag_evidence is None or not result.sources):
            return GuardVerdict(False, "OUTPUT_GUARD_RAG_EVIDENCE_MISSING")
        if intent is Intent.MIXED_ANALYSIS and (
            result.metric_evidence is None or result.rag_evidence is None or not result.sources
        ):
            return GuardVerdict(False, "OUTPUT_GUARD_MIXED_EVIDENCE_MISSING")
        metric = next(
            (item.metric_result for item in artifacts if item.metric_result is not None), None
        )
        rag = next((item.rag_result for item in artifacts if item.rag_result is not None), None)
        snapshot = next(
            (item.snapshot_result for item in artifacts if item.snapshot_result is not None), None
        )
        if metric is not None and result.metric_evidence != metric.evidence:
            return GuardVerdict(False, "OUTPUT_GUARD_METRIC_REFERENCE_MISMATCH")
        if rag is not None and (
            result.rag_evidence != rag.evidence or result.sources != rag.sources
        ):
            return GuardVerdict(False, "OUTPUT_GUARD_RAG_REFERENCE_MISMATCH")

        from app.structured_metrics import render_metric_query_result, render_trend_query_result

        if intent in {
            Intent.STRUCTURED_METRIC,
            Intent.FINANCE_METRIC,
            Intent.CRM_METRIC,
            Intent.TREND_METRIC,
        }:
            renderer = (
                render_trend_query_result
                if intent is Intent.TREND_METRIC or result.answer_mode == "controlled_trend"
                else render_metric_query_result
            )
            if result.answer != renderer(metric):
                return GuardVerdict(False, "OUTPUT_GUARD_FACTS_UNSUPPORTED")
        if intent is Intent.RAG_DOCUMENT and result.answer != rag.text:
            return GuardVerdict(False, "OUTPUT_GUARD_RAG_TEXT_UNSUPPORTED")
        if intent is Intent.MIXED_ANALYSIS:
            from app.mixed_analysis import MixedEvidenceBundle, render_evidence_only_bundle

            bundle = MixedEvidenceBundle(metric, rag)
            if result.answer != render_evidence_only_bundle(bundle):
                return MixedOrganizerOutputGuard().evaluate_rendered(result.answer, bundle)
        if snapshot is not None:
            from app.domain_snapshots import render_snapshot_result

            if result.answer != render_snapshot_result(snapshot):
                return GuardVerdict(False, "OUTPUT_GUARD_SNAPSHOT_TEXT_UNSUPPORTED")
        return GuardVerdict(True)
