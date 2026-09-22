# =============================================================================
# QA Core 模块说明：backend/app/agent_lifecycle.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""受控 Agent/Skill 生命周期。

网页只能复制既有 Agent 并调整显示名称、说明和计划生效时间；Skill 文件、工具、
角色、模型策略、委派和写入权限全部来自受控注册表，不能由请求体提交或修改。
发布门禁复用 G1-G7 状态机，候选在灰度期间只以会话稳定选择临时装载。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import Callable

from app.multi_agent_control_plane import (
    AgentDefinition,
    DefinitionState,
    LocalMultiAgentControlPlane,
)
from app.multi_agent_store import MultiAgentDefinitionStore
from app.release_governance import ReleaseCandidate, ReleaseGovernanceError, ReleaseGovernanceStore


class AgentLifecycleError(RuntimeError):
    """Agent 版本、时间或发布状态不满足受控合同。"""


class AgentLifecycleService:
    """连接只读 Agent 草稿、G1-G7 与运行时会话选择。"""

    def __init__(
        self,
        *,
        definition_store: MultiAgentDefinitionStore,
        release_store: ReleaseGovernanceStore,
        reviewed_contract_ref_provider: Callable[[], str],
        clock=None,
    ) -> None:
        self._definition_store = definition_store
        self._release_store = release_store
        self._reviewed_contract_ref_provider = reviewed_contract_ref_provider
        self._clock = clock or (lambda: datetime.now(UTC))

    def list_versions(self, *, agent_key: str) -> tuple[AgentDefinition, ...]:
        return self._definition_store.list_agent_versions(agent_key=agent_key)

    def create_metadata_draft(
        self,
        *,
        agent_key: str,
        source_version: str,
        version: str,
        display_name: str,
        description: str,
    ) -> AgentDefinition:
        return self._definition_store.create_agent_metadata_draft(
            agent_key=agent_key,
            source_version=source_version,
            version=version,
            display_name=display_name,
            description=description,
        )

    def validate_draft(self, agent: AgentDefinition) -> None:
        self._definition_store.validate_agent_draft(agent)
        source = self._definition_store.get_agent_version(
            agent_key=agent.agent_key, version=agent.version
        )
        if source is not None:
            raise AgentLifecycleError("AGENT_DRAFT_VERSION_ALREADY_EXISTS")

    def bootstrap_baseline(
        self,
        *,
        agent: AgentDefinition,
        baseline_ref: str,
        actor: str,
        baseline_summary: dict[str, object],
    ) -> ReleaseCandidate:
        if agent.state is not DefinitionState.REGISTERED or agent.row_version is None:
            raise AgentLifecycleError("AGENT_BASELINE_NOT_REGISTERED")
        return self._release_store.bootstrap_agent_stable_release(
            agent_key=agent.agent_key,
            agent_version=agent.version,
            agent_row_version=agent.row_version,
            baseline_ref=baseline_ref,
            reviewed_contract_ref=self._reviewed_contract_ref_provider(),
            acknowledged_by_username=actor,
            baseline_summary=baseline_summary,
        )

    def create_candidate(
        self,
        *,
        agent: AgentDefinition,
        baseline_ref: str,
        effective_from: datetime,
    ) -> ReleaseCandidate:
        if agent.state is not DefinitionState.DRAFT or agent.row_version is None:
            raise AgentLifecycleError("AGENT_CANDIDATE_DRAFT_REQUIRED")
        if effective_from.tzinfo is None or effective_from <= self._now():
            raise AgentLifecycleError("AGENT_EFFECTIVE_TIME_INVALID")
        self._definition_store.validate_agent_draft(agent)
        active = self._release_store.select_for_session(
            workflow_key=self._release_store.agent_subject_key(agent.agent_key),
            session_id="agent-lifecycle-baseline",
        )
        if active is None or active.state != "active":
            raise AgentLifecycleError("AGENT_STABLE_BASELINE_MISSING")
        return self._release_store.create_agent_candidate(
            agent_key=agent.agent_key,
            agent_version=agent.version,
            agent_row_version=agent.row_version,
            baseline_ref=baseline_ref,
            reviewed_contract_ref=self._reviewed_contract_ref_provider(),
            effective_from=effective_from,
        )

    def selected_agent_for_session(
        self, *, agent: AgentDefinition, session_id: str
    ) -> tuple[AgentDefinition, str | None]:
        """只在已到生效时间的 canary 中返回临时 registered 版本。"""
        try:
            selected = self._release_store.select_for_session(
                workflow_key=self._release_store.agent_subject_key(agent.agent_key),
                session_id=session_id,
            )
        except ReleaseGovernanceError:
            return agent, None
        if selected is None or selected.state != "canary":
            return agent, None
        if selected.reviewed_contract_ref != self._reviewed_contract_ref_provider():
            return agent, None
        candidate = self._definition_store.get_agent_version(
            agent_key=agent.agent_key,
            version=selected.workflow_version,
        )
        if (
            candidate is None
            or candidate.state is not DefinitionState.DRAFT
            or candidate.row_version != selected.workflow_row_version
            or candidate.tool_names != agent.tool_names
            or candidate.skill_names != agent.skill_names
            or candidate.role is not agent.role
            or candidate.model_policy is not agent.model_policy
            or candidate.can_delegate != agent.can_delegate
            or candidate.can_write != agent.can_write
        ):
            return agent, None
        return replace(candidate, state=DefinitionState.REGISTERED), selected.release_id

    def control_plane_for_session(
        self, *, fallback: LocalMultiAgentControlPlane, session_id: str
    ) -> tuple[LocalMultiAgentControlPlane, str | None]:
        agents: list[AgentDefinition] = []
        release_refs: list[str] = []
        for agent in fallback.list_agents():
            selected, release_ref = self.selected_agent_for_session(
                agent=agent, session_id=session_id
            )
            agents.append(selected)
            if release_ref:
                release_refs.append(release_ref)
        if not release_refs:
            return fallback, None
        # 每次仅允许一个 Agent 候选命中，否则不执行任何灰度候选，避免单条轨迹
        # 无法清晰归属发布健康的组合版本。
        if len(set(release_refs)) != 1:
            return fallback, None
        try:
            return LocalMultiAgentControlPlane(
                agents=tuple(agents), workflows=fallback.list_workflows()
            ), release_refs[0]
        except ValueError:
            return fallback, None

    def _now(self) -> datetime:
        value = self._clock()
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
