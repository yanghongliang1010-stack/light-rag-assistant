# =============================================================================
# QA Core 模块说明：backend/app/release_selector.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""按会话稳定哈希选择工作流稳定版或已批准灰度候选。"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable

from app.multi_agent_control_plane import DefinitionState, Intent, WorkflowDefinition
from app.multi_agent_store import MultiAgentDefinitionStore
from app.release_governance import ReleaseGovernanceStore


@dataclass(frozen=True)
class ReleaseWorkflowSelection:
    """一次会话稳定选择的工作流与安全发布引用。"""

    workflow: WorkflowDefinition | None
    release_ref: str | None = None


class ReleaseWorkflowSelector:
    """灰度候选不会提前写为 registered，只在命中会话的当前回合临时装载。"""

    def __init__(
        self,
        *,
        release_store: ReleaseGovernanceStore,
        definition_store: MultiAgentDefinitionStore,
        reviewed_contract_ref_provider: Callable[[], str] | None = None,
    ) -> None:
        self._release_store = release_store
        self._definition_store = definition_store
        self._reviewed_contract_ref_provider = reviewed_contract_ref_provider

    def workflow_for(
        self,
        *,
        intent: Intent,
        session_id: str,
        fallback: WorkflowDefinition | None,
    ) -> WorkflowDefinition | None:
        return self.selection_for(intent=intent, session_id=session_id, fallback=fallback).workflow

    def selection_for(
        self,
        *,
        intent: Intent,
        session_id: str,
        fallback: WorkflowDefinition | None,
    ) -> ReleaseWorkflowSelection:
        """选择稳定版或已锁定合同的灰度候选，并返回安全发布引用。"""
        if fallback is None:
            return ReleaseWorkflowSelection(None)
        selected = self._release_store.select_for_session(
            workflow_key=fallback.workflow_key,
            session_id=session_id,
        )
        if selected is None or selected.state != "canary":
            return ReleaseWorkflowSelection(fallback)
        if self._reviewed_contract_ref_provider is not None:
            try:
                current_contract_ref = self._reviewed_contract_ref_provider()
            except Exception:
                # 发布校验输入不可用时只服务已稳定版本，不能继续采用旧候选。
                return ReleaseWorkflowSelection(fallback)
            if selected.reviewed_contract_ref != current_contract_ref:
                return ReleaseWorkflowSelection(fallback)
        candidate = self._definition_store.get_workflow_version(
            workflow_key=selected.workflow_key,
            version=selected.workflow_version,
        )
        # 候选定义在任何变化后均失去选择资格，稳定版继续服务；不能让新草稿
        # 借用旧批准/旧灰度会话执行。
        if (
            candidate is None
            or candidate.state is not DefinitionState.DRAFT
            or candidate.row_version != selected.workflow_row_version
            or intent not in candidate.route_intents
        ):
            return ReleaseWorkflowSelection(fallback)
        return ReleaseWorkflowSelection(
            replace(candidate, state=DefinitionState.REGISTERED), release_ref=selected.release_id
        )
