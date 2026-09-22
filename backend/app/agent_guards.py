# =============================================================================
# QA Core 模块说明：backend/app/agent_guards.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""多 Agent 证据与输出守卫的可执行、无正文策略。

守卫只检查已经受控产生的结果对象、版本和来源凭证；不读取用户问题、
Prompt、模型思维链或业务原始明细。它们返回稳定原因码，供固定图在输出前
拒答，而不是把 Guard 作为只展示在 Studio 中的占位角色。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Iterable

from app.agent_skill_registry import AgentSkillRuntimeRule, runtime_rules_enforceable
from app.multi_agent_control_plane import Intent

if TYPE_CHECKING:
    from app.multi_agent_engine import StepArtifact
    from app.service import AssistantResult


GUARD_CONTRACT_VERSION = "agent-evidence-output-guard-v1"


@dataclass(frozen=True)
class GuardVerdict:
    passed: bool
    reason_code: str | None = None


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
        if not result.answer.strip() or len(result.answer) > 10_000:
            return GuardVerdict(False, "OUTPUT_GUARD_ANSWER_CONTRACT_INVALID")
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
        return GuardVerdict(True)
