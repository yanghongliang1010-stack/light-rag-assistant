# =============================================================================
# QA Core 模块说明：backend/app/release_governance.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""本地多 Agent 的七道发布门禁状态机。

该模块只管理版本、聚合门禁和健康事件；不会执行模型、工具或业务查询，且不会
保存问题/回答/Prompt/工具参数。它既可用于 SQLite 自动回归，也可用于 Pilot
PostgreSQL 的持久审计。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Mapping
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.engine import Engine

from app.import_models import (
    agent_definition,
    agent_release_candidate,
    agent_release_event,
    workflow_definition,
)
from app.multi_agent_control_plane import DefinitionState

RELEASE_GOVERNANCE_CONTRACT = "agent-release-governance-v1"
HEALTH_FAILURE_ROLLBACK_THRESHOLD = 3
ROLLOUT_STEPS = frozenset({10, 25, 50, 100})
_GATE_TRANSITIONS = {
    "agent_evaluation": ("draft", "evaluated", "agent_evaluated"),
    "tool_permission": ("evaluated", "tool_checked", "tool_permission_checked"),
    "security": ("tool_checked", "security_checked", "security_checked"),
    "regression": ("security_checked", "regression_checked", "regression_checked"),
}


class ReleaseGovernanceError(RuntimeError):
    """发布状态、门禁、乐观锁或元数据不满足合同时的稳定错误。"""


@dataclass(frozen=True)
class ReleaseCandidate:
    release_id: str
    workflow_key: str
    workflow_version: str
    workflow_row_version: int
    state: str
    baseline_ref: str
    reviewed_contract_ref: str | None
    effective_from: datetime | None
    gate_summary: dict[str, object]
    approved_by_username: str | None
    approved_at: datetime | None
    rollout_percent: int
    stable_release_id: str | None
    rollback_reason: str | None
    health_failure_count: int
    row_version: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ReleaseEvent:
    event_id: str
    release_id: str
    event_type: str
    reason_code: str | None
    metadata: dict[str, object]
    created_at: datetime


class ReleaseGovernanceStore:
    """不可跳关的候选、批准、灰度和自动回滚持久化状态机。"""

    def __init__(self, engine: Engine, *, clock=None) -> None:
        self.engine = engine
        self._clock = clock or (lambda: datetime.now(UTC))

    def create_candidate(
        self,
        *,
        workflow_key: str,
        workflow_version: str,
        baseline_ref: str,
        reviewed_contract_ref: str,
        workflow_row_version: int = 1,
        effective_from: datetime | None = None,
    ) -> ReleaseCandidate:
        if (
            not workflow_key
            or not workflow_version
            or not baseline_ref
            or not _valid_reviewed_contract_ref(reviewed_contract_ref)
            or workflow_row_version < 1
        ):
            raise ReleaseGovernanceError("RELEASE_CANDIDATE_INVALID")
        now = self._now()
        if effective_from is not None:
            if effective_from.tzinfo is None or effective_from < now:
                raise ReleaseGovernanceError("RELEASE_EFFECTIVE_TIME_INVALID")
        release_id = str(uuid4())
        with self.engine.begin() as connection:
            existing = connection.execute(
                select(agent_release_candidate.c.release_id).where(
                    agent_release_candidate.c.workflow_key == workflow_key,
                    agent_release_candidate.c.workflow_version == workflow_version,
                )
            ).scalar_one_or_none()
            if existing is not None:
                raise ReleaseGovernanceError("RELEASE_CANDIDATE_EXISTS")
            stable_release_id = connection.execute(
                select(agent_release_candidate.c.release_id)
                .where(
                    agent_release_candidate.c.workflow_key == workflow_key,
                    agent_release_candidate.c.state == "active",
                )
                .order_by(agent_release_candidate.c.updated_at.desc())
                .limit(1)
            ).scalar_one_or_none()
            values = {
                "release_id": release_id,
                "workflow_key": workflow_key,
                "workflow_version": workflow_version,
                "workflow_row_version": workflow_row_version,
                "state": "draft",
                "baseline_ref": baseline_ref,
                "reviewed_contract_ref": reviewed_contract_ref,
                "effective_from": effective_from,
                "gate_summary": {},
                "approved_by_username": None,
                "approved_at": None,
                "rollout_percent": 0,
                "stable_release_id": stable_release_id,
                "rollback_reason": None,
                "health_failure_count": 0,
                "row_version": 1,
                "created_at": now,
                "updated_at": now,
            }
            connection.execute(agent_release_candidate.insert().values(**values))
            self._event(
                connection, release_id, "candidate_created", None, {"baseline_ref": baseline_ref}
            )
        return self.get_candidate(release_id)

    def bootstrap_stable_release(
        self,
        *,
        workflow_key: str,
        workflow_version: str,
        baseline_ref: str,
        reviewed_contract_ref: str,
        acknowledged_by_username: str,
        workflow_row_version: int = 1,
        baseline_summary: Mapping[str, object] | None = None,
        effective_from: datetime | None = None,
    ) -> ReleaseCandidate:
        """显式登记治理启用前的稳定版本，给首次灰度提供可回退目标。

        这不是发布捷径：仅允许没有任何候选记录的既有稳定版本调用，且必须留下
        管理员确认。新版本仍须从 draft 依次通过全部七道门禁。
        """
        if (
            not all((workflow_key, workflow_version, baseline_ref, acknowledged_by_username))
            or not _valid_reviewed_contract_ref(reviewed_contract_ref)
            or workflow_row_version < 1
        ):
            raise ReleaseGovernanceError("RELEASE_BOOTSTRAP_INVALID")
        now = self._now()
        safe_baseline_summary = _safe_summary(baseline_summary or {})
        with self.engine.begin() as connection:
            existing = connection.execute(
                select(agent_release_candidate.c.release_id)
                .where(agent_release_candidate.c.workflow_key == workflow_key)
                .limit(1)
            ).scalar_one_or_none()
            if existing is not None:
                raise ReleaseGovernanceError("RELEASE_BOOTSTRAP_ALREADY_INITIALIZED")
            release_id = str(uuid4())
            if effective_from is not None and (
                effective_from.tzinfo is None or effective_from > now
            ):
                raise ReleaseGovernanceError("RELEASE_EFFECTIVE_TIME_INVALID")
            connection.execute(
                agent_release_candidate.insert().values(
                    release_id=release_id,
                    workflow_key=workflow_key,
                    workflow_version=workflow_version,
                    workflow_row_version=workflow_row_version,
                    state="active",
                    baseline_ref=baseline_ref,
                    reviewed_contract_ref=reviewed_contract_ref,
                    effective_from=effective_from or now,
                    gate_summary={"bootstrap_acknowledged": True, **safe_baseline_summary},
                    approved_by_username=acknowledged_by_username[:64],
                    approved_at=now,
                    rollout_percent=100,
                    stable_release_id=None,
                    rollback_reason=None,
                    health_failure_count=0,
                    row_version=1,
                    created_at=now,
                    updated_at=now,
                )
            )
            self._event(
                connection,
                release_id,
                "baseline_bootstrapped",
                None,
                {"acknowledged_by": acknowledged_by_username[:64]},
            )
        return self.get_candidate(release_id)

    def get_candidate(self, release_id: str) -> ReleaseCandidate:
        with self.engine.connect() as connection:
            row = (
                connection.execute(
                    select(agent_release_candidate).where(
                        agent_release_candidate.c.release_id == release_id
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            raise ReleaseGovernanceError("RELEASE_CANDIDATE_NOT_FOUND")
        return _candidate_from_row(row)

    def list_candidates(self, *, workflow_key: str | None = None) -> tuple[ReleaseCandidate, ...]:
        statement = select(agent_release_candidate).order_by(
            agent_release_candidate.c.updated_at.desc()
        )
        if workflow_key:
            statement = statement.where(agent_release_candidate.c.workflow_key == workflow_key)
        with self.engine.connect() as connection:
            rows = connection.execute(statement).mappings().all()
        return tuple(_candidate_from_row(row) for row in rows)

    def list_events(self, *, release_id: str) -> tuple[ReleaseEvent, ...]:
        with self.engine.connect() as connection:
            rows = (
                connection.execute(
                    select(agent_release_event)
                    .where(agent_release_event.c.release_id == release_id)
                    .order_by(
                        agent_release_event.c.created_at.asc(), agent_release_event.c.event_id.asc()
                    )
                )
                .mappings()
                .all()
            )
        return tuple(
            ReleaseEvent(
                event_id=str(row["event_id"]),
                release_id=str(row["release_id"]),
                event_type=str(row["event_type"]),
                reason_code=str(row["reason_code"]) if row["reason_code"] else None,
                metadata=dict(row["metadata_json"] or {}),
                created_at=row["created_at"],
            )
            for row in rows
        )

    def record_gate(
        self,
        *,
        release_id: str,
        gate: str,
        passed: bool,
        summary: Mapping[str, object],
        expected_row_version: int,
    ) -> ReleaseCandidate:
        try:
            expected_state, next_state, event_type = _GATE_TRANSITIONS[gate]
        except KeyError as error:
            raise ReleaseGovernanceError("RELEASE_GATE_UNKNOWN") from error
        safe_summary = _safe_summary(summary)
        with self.engine.begin() as connection:
            row = self._locked_row(connection, release_id, expected_row_version)
            if row["state"] != expected_state:
                raise ReleaseGovernanceError("RELEASE_GATE_STATE_INVALID")
            merged = dict(row["gate_summary"] or {})
            merged[gate] = {"passed": bool(passed), **safe_summary}
            state = next_state if passed else "rejected"
            reason = None if passed else f"{gate.upper()}_FAILED"
            self._transition(
                connection,
                row,
                state=state,
                gate_summary=merged,
                rollback_reason=reason,
            )
            self._event(
                connection, release_id, event_type if passed else "rejected", reason, {"gate": gate}
            )
        return self.get_candidate(release_id)

    def request_approval(self, *, release_id: str, expected_row_version: int) -> ReleaseCandidate:
        with self.engine.begin() as connection:
            row = self._locked_row(connection, release_id, expected_row_version)
            if row["state"] != "regression_checked":
                raise ReleaseGovernanceError("RELEASE_APPROVAL_NOT_READY")
            self._transition(connection, row, state="awaiting_approval")
            self._event(connection, release_id, "approval_requested", None, {})
        return self.get_candidate(release_id)

    def approve(
        self, *, release_id: str, username: str, expected_row_version: int
    ) -> ReleaseCandidate:
        if not username or len(username) > 64:
            raise ReleaseGovernanceError("RELEASE_APPROVER_INVALID")
        now = self._now()
        with self.engine.begin() as connection:
            row = self._locked_row(connection, release_id, expected_row_version)
            if row["state"] != "awaiting_approval":
                raise ReleaseGovernanceError("RELEASE_APPROVAL_STATE_INVALID")
            self._transition(
                connection,
                row,
                state="approved",
                approved_by_username=username,
                approved_at=now,
            )
            self._event(connection, release_id, "approved", None, {"approver": username})
        return self.get_candidate(release_id)

    def set_rollout(
        self, *, release_id: str, percent: int, expected_row_version: int
    ) -> ReleaseCandidate:
        if percent not in ROLLOUT_STEPS:
            raise ReleaseGovernanceError("RELEASE_ROLLOUT_PERCENT_INVALID")
        with self.engine.begin() as connection:
            row = self._locked_row(connection, release_id, expected_row_version)
            if row["state"] not in {"approved", "canary"}:
                raise ReleaseGovernanceError("RELEASE_CANARY_STATE_INVALID")
            if not row["stable_release_id"]:
                raise ReleaseGovernanceError("RELEASE_STABLE_BASELINE_MISSING")
            current_percent = int(row["rollout_percent"])
            expected_percent = (
                10 if row["state"] == "approved" else {10: 25, 25: 50, 50: 100}.get(current_percent)
            )
            if percent != expected_percent:
                raise ReleaseGovernanceError("RELEASE_ROLLOUT_SEQUENCE_INVALID")
            next_state = "canary"
            self._transition(connection, row, state=next_state, rollout_percent=percent)
            event = "canary_started" if row["state"] == "approved" else "rollout_changed"
            self._event(connection, release_id, event, None, {"rollout_percent": percent})
        return self.get_candidate(release_id)

    def promote(self, *, release_id: str, expected_row_version: int) -> ReleaseCandidate:
        """仅测试状态机使用的提升；生产 API 必须使用 activate_candidate。"""
        with self.engine.begin() as connection:
            row = self._locked_row(connection, release_id, expected_row_version)
            if row["state"] != "canary" or int(row["rollout_percent"]) != 100:
                raise ReleaseGovernanceError("RELEASE_PROMOTION_NOT_READY")
            if row["stable_release_id"]:
                connection.execute(
                    agent_release_candidate.update()
                    .where(
                        agent_release_candidate.c.release_id == row["stable_release_id"],
                        agent_release_candidate.c.state == "active",
                    )
                    .values(state="superseded", updated_at=self._now())
                )
            self._transition(connection, row, state="active")
            self._event(connection, release_id, "promoted", None, {"rollout_percent": 100})
        return self.get_candidate(release_id)

    def activate_candidate(self, *, release_id: str, expected_row_version: int) -> ReleaseCandidate:
        """原子推广候选工作流或 Agent 并更新稳定版本指针。

        候选在灰度阶段始终保留为数据库草稿，由会话选择器临时读取；只有 100%
        推广时才在同一事务中把候选定义设为 registered、旧稳定定义设为
        superseded。这样旧的直接发布 API 不能留下“控制面已切换、发布状态未切换”
        的半完成状态。
        """
        with self.engine.begin() as connection:
            row = self._locked_row(connection, release_id, expected_row_version)
            if row["state"] != "canary" or int(row["rollout_percent"]) != 100:
                raise ReleaseGovernanceError("RELEASE_PROMOTION_NOT_READY")
            candidate_definition = self._locked_workflow_definition(connection, row)
            if candidate_definition["state"] != DefinitionState.DRAFT.value:
                raise ReleaseGovernanceError("RELEASE_SUBJECT_STATE_INVALID")
            self._set_subject_state(
                connection,
                candidate_definition,
                state=DefinitionState.REGISTERED.value,
            )
            if row["stable_release_id"]:
                stable = self._locked_release(connection, str(row["stable_release_id"]))
                if stable is not None:
                    stable_definition = self._find_subject_definition(connection, stable)
                    if (
                        stable_definition is not None
                        and stable_definition["state"] == DefinitionState.REGISTERED.value
                    ):
                        self._set_subject_state(
                            connection,
                            stable_definition,
                            state=DefinitionState.SUPERSEDED.value,
                        )
                    connection.execute(
                        agent_release_candidate.update()
                        .where(
                            agent_release_candidate.c.release_id == row["stable_release_id"],
                            agent_release_candidate.c.state == "active",
                        )
                        .values(state="superseded", updated_at=self._now())
                    )
            self._transition(connection, row, state="active")
            self._event(connection, release_id, "promoted", None, {"rollout_percent": 100})
        return self.get_candidate(release_id)

    def record_health(
        self,
        *,
        release_id: str,
        healthy: bool,
        reason_code: str | None = None,
    ) -> ReleaseCandidate:
        """写入健康事件；连续三次失败自动回滚，健康不包含请求正文。"""
        with self.engine.begin() as connection:
            row = self._locked_row(connection, release_id, expected_row_version=None)
            if row["state"] not in {"canary", "active"}:
                raise ReleaseGovernanceError("RELEASE_HEALTH_STATE_INVALID")
            if healthy:
                self._transition(connection, row, health_failure_count=0)
                self._event(connection, release_id, "health_passed", None, {})
            else:
                failures = int(row["health_failure_count"]) + 1
                if failures < HEALTH_FAILURE_ROLLBACK_THRESHOLD:
                    self._transition(connection, row, health_failure_count=failures)
                    self._event(
                        connection, release_id, "health_failed", reason_code, {"count": failures}
                    )
                else:
                    self._rollback_locked(
                        connection, row, reason_code or "RELEASE_HEALTH_THRESHOLD"
                    )
        return self.get_candidate(release_id)

    def rollback(
        self, *, release_id: str, reason_code: str, expected_row_version: int
    ) -> ReleaseCandidate:
        with self.engine.begin() as connection:
            row = self._locked_row(connection, release_id, expected_row_version)
            if row["state"] not in {"approved", "canary", "active"}:
                raise ReleaseGovernanceError("RELEASE_ROLLBACK_STATE_INVALID")
            self._rollback_locked(connection, row, reason_code)
        return self.get_candidate(release_id)

    def select_for_session(self, *, workflow_key: str, session_id: str) -> ReleaseCandidate | None:
        """按会话稳定哈希选择本地模拟灰度候选或稳定版。"""
        if not workflow_key or not session_id:
            raise ReleaseGovernanceError("RELEASE_SELECTOR_INPUT_INVALID")
        candidates = self.list_candidates(workflow_key=workflow_key)
        canary = next((item for item in candidates if item.state == "canary"), None)
        active = next((item for item in candidates if item.state == "active"), None)
        if canary is not None and self._is_effective(canary):
            bucket = int(sha256(session_id.encode("utf-8")).hexdigest()[:8], 16) % 100
            if bucket < canary.rollout_percent:
                return canary
        return active

    @staticmethod
    def agent_subject_key(agent_key: str) -> str:
        """隔离 Agent 生命周期与工作流键空间；网页不可自行构造权限主体。"""
        if not agent_key or ":" in agent_key:
            raise ReleaseGovernanceError("RELEASE_AGENT_SUBJECT_INVALID")
        return f"agent:{agent_key}"

    def create_agent_candidate(
        self,
        *,
        agent_key: str,
        agent_version: str,
        agent_row_version: int,
        baseline_ref: str,
        reviewed_contract_ref: str,
        effective_from: datetime,
    ) -> ReleaseCandidate:
        return self.create_candidate(
            workflow_key=self.agent_subject_key(agent_key),
            workflow_version=agent_version,
            workflow_row_version=agent_row_version,
            baseline_ref=baseline_ref,
            reviewed_contract_ref=reviewed_contract_ref,
            effective_from=effective_from,
        )

    def bootstrap_agent_stable_release(
        self,
        *,
        agent_key: str,
        agent_version: str,
        agent_row_version: int,
        baseline_ref: str,
        reviewed_contract_ref: str,
        acknowledged_by_username: str,
        baseline_summary: Mapping[str, object] | None = None,
    ) -> ReleaseCandidate:
        return self.bootstrap_stable_release(
            workflow_key=self.agent_subject_key(agent_key),
            workflow_version=agent_version,
            workflow_row_version=agent_row_version,
            baseline_ref=baseline_ref,
            reviewed_contract_ref=reviewed_contract_ref,
            acknowledged_by_username=acknowledged_by_username,
            baseline_summary=baseline_summary,
        )

    def _rollback_locked(self, connection, row: Mapping[str, object], reason_code: str) -> None:
        stable_release_id = row.get("stable_release_id")
        if row["state"] == "active":
            current_definition = self._find_subject_definition(connection, row)
            if (
                current_definition is not None
                and current_definition["state"] == DefinitionState.REGISTERED.value
            ):
                self._set_subject_state(
                    connection,
                    current_definition,
                    state=DefinitionState.SUPERSEDED.value,
                )
        if stable_release_id:
            stable = self._locked_release(connection, str(stable_release_id))
            if stable is not None:
                stable_definition = self._find_subject_definition(connection, stable)
                if (
                    stable_definition is not None
                    and stable_definition["state"] == DefinitionState.SUPERSEDED.value
                ):
                    self._set_subject_state(
                        connection,
                        stable_definition,
                        state=DefinitionState.REGISTERED.value,
                    )
            connection.execute(
                agent_release_candidate.update()
                .where(agent_release_candidate.c.release_id == stable_release_id)
                .values(state="active", updated_at=self._now())
            )
        self._transition(
            connection,
            row,
            state="rolled_back",
            rollout_percent=0,
            rollback_reason=reason_code,
            health_failure_count=HEALTH_FAILURE_ROLLBACK_THRESHOLD,
        )
        self._event(connection, str(row["release_id"]), "rolled_back", reason_code, {})

    def _locked_release(self, connection, release_id: str) -> dict | None:
        release = (
            connection.execute(
                select(agent_release_candidate).where(
                    agent_release_candidate.c.release_id == release_id
                )
            )
            .mappings()
            .first()
        )
        return dict(release) if release is not None else None

    def _find_subject_definition(self, connection, release: Mapping[str, object]) -> dict | None:
        if self._is_agent_subject(release):
            return self._find_agent_definition(connection, release)
        return self._find_workflow_definition(connection, release)

    def _find_workflow_definition(self, connection, release: Mapping[str, object]) -> dict | None:
        definition = (
            connection.execute(
                select(workflow_definition).where(
                    workflow_definition.c.workflow_key == release["workflow_key"],
                    workflow_definition.c.version == release["workflow_version"],
                )
            )
            .mappings()
            .first()
        )
        return dict(definition) if definition is not None else None

    def _find_agent_definition(self, connection, release: Mapping[str, object]) -> dict | None:
        agent_key = str(release["workflow_key"]).removeprefix("agent:")
        definition = (
            connection.execute(
                select(agent_definition).where(
                    agent_definition.c.agent_key == agent_key,
                    agent_definition.c.version == release["workflow_version"],
                )
            )
            .mappings()
            .first()
        )
        return dict(definition) if definition is not None else None

    def _locked_workflow_definition(self, connection, release: Mapping[str, object]) -> dict:
        definition = self._find_subject_definition(connection, release)
        if definition is None:
            raise ReleaseGovernanceError("RELEASE_SUBJECT_NOT_FOUND")
        if int(definition["row_version"]) != int(release["workflow_row_version"]):
            raise ReleaseGovernanceError("RELEASE_SUBJECT_VERSION_CHANGED")
        return definition

    def _set_workflow_state(
        self, connection, definition: Mapping[str, object], *, state: str
    ) -> None:
        updated = connection.execute(
            workflow_definition.update()
            .where(
                workflow_definition.c.definition_id == definition["definition_id"],
                workflow_definition.c.row_version == definition["row_version"],
            )
            .values(
                state=state, row_version=int(definition["row_version"]) + 1, updated_at=self._now()
            )
        )
        if updated.rowcount != 1:
            raise ReleaseGovernanceError("RELEASE_WORKFLOW_OPTIMISTIC_CONFLICT")

    def _set_subject_state(
        self, connection, definition: Mapping[str, object], *, state: str
    ) -> None:
        table = agent_definition if "agent_key" in definition else workflow_definition
        updated = connection.execute(
            table.update()
            .where(
                table.c.definition_id == definition["definition_id"],
                table.c.row_version == definition["row_version"],
            )
            .values(
                state=state,
                row_version=int(definition["row_version"]) + 1,
                updated_at=self._now(),
            )
        )
        if updated.rowcount != 1:
            raise ReleaseGovernanceError("RELEASE_SUBJECT_OPTIMISTIC_CONFLICT")

    @staticmethod
    def _is_agent_subject(release: Mapping[str, object] | ReleaseCandidate) -> bool:
        return str(
            release.workflow_key
            if isinstance(release, ReleaseCandidate)
            else release["workflow_key"]
        ).startswith("agent:")

    def _is_effective(self, candidate: ReleaseCandidate) -> bool:
        if candidate.effective_from is None:
            return True
        effective_from = candidate.effective_from
        if effective_from.tzinfo is None:
            effective_from = effective_from.replace(tzinfo=UTC)
        return effective_from <= self._now()

    def _locked_row(self, connection, release_id: str, expected_row_version: int | None) -> dict:
        row = (
            connection.execute(
                select(agent_release_candidate).where(
                    agent_release_candidate.c.release_id == release_id
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise ReleaseGovernanceError("RELEASE_CANDIDATE_NOT_FOUND")
        if expected_row_version is not None and int(row["row_version"]) != expected_row_version:
            raise ReleaseGovernanceError("RELEASE_OPTIMISTIC_CONFLICT")
        return dict(row)

    def _transition(
        self, connection, row: Mapping[str, object], *, state: str | None = None, **values
    ) -> None:
        next_values = dict(values)
        if state is not None:
            next_values["state"] = state
        next_values["row_version"] = int(row["row_version"]) + 1
        next_values["updated_at"] = self._now()
        updated = connection.execute(
            agent_release_candidate.update()
            .where(
                agent_release_candidate.c.release_id == row["release_id"],
                agent_release_candidate.c.row_version == row["row_version"],
            )
            .values(**next_values)
        )
        if updated.rowcount != 1:
            raise ReleaseGovernanceError("RELEASE_OPTIMISTIC_CONFLICT")

    def _event(
        self,
        connection,
        release_id: str,
        event_type: str,
        reason_code: str | None,
        metadata: Mapping[str, object],
    ) -> None:
        connection.execute(
            agent_release_event.insert().values(
                event_id=str(uuid4()),
                release_id=release_id,
                event_type=event_type,
                reason_code=reason_code,
                metadata_json=_safe_summary(metadata),
                created_at=self._now(),
            )
        )

    def _now(self) -> datetime:
        value = self._clock()
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _safe_summary(summary: Mapping[str, object]) -> dict[str, object]:
    """门禁元数据仅允许小型标量/聚合，拒绝正文和递归结构。"""
    if len(summary) > 16:
        raise ReleaseGovernanceError("RELEASE_SUMMARY_INVALID")
    output: dict[str, object] = {}
    for key, value in summary.items():
        if (
            not isinstance(key, str)
            or not key
            or len(key) > 48
            or key.lower()
            in {"answer", "content", "prompt", "question", "raw_data", "tool_arguments"}
        ):
            raise ReleaseGovernanceError("RELEASE_SUMMARY_INVALID")
        if isinstance(value, (bool, int, float)) or value is None:
            output[key] = value
        elif (
            isinstance(value, str)
            and len(value) <= 96
            and "\n" not in value
            and "\x00" not in value
        ):
            output[key] = value
        else:
            raise ReleaseGovernanceError("RELEASE_SUMMARY_INVALID")
    return output


def _candidate_from_row(row: Mapping[str, object]) -> ReleaseCandidate:
    return ReleaseCandidate(
        release_id=str(row["release_id"]),
        workflow_key=str(row["workflow_key"]),
        workflow_version=str(row["workflow_version"]),
        workflow_row_version=int(row["workflow_row_version"]),
        state=str(row["state"]),
        baseline_ref=str(row["baseline_ref"]),
        reviewed_contract_ref=(
            str(row["reviewed_contract_ref"]) if row["reviewed_contract_ref"] else None
        ),
        effective_from=_as_utc(row["effective_from"]),
        gate_summary=dict(row["gate_summary"] or {}),
        approved_by_username=(
            str(row["approved_by_username"]) if row["approved_by_username"] is not None else None
        ),
        approved_at=row["approved_at"],
        rollout_percent=int(row["rollout_percent"]),
        stable_release_id=(str(row["stable_release_id"]) if row["stable_release_id"] else None),
        rollback_reason=str(row["rollback_reason"]) if row["rollback_reason"] else None,
        health_failure_count=int(row["health_failure_count"]),
        row_version=int(row["row_version"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _valid_reviewed_contract_ref(value: str) -> bool:
    return (
        value.startswith("reviewed-")
        and len(value) == 33
        and all(character in "0123456789abcdef" for character in value.removeprefix("reviewed-"))
    )


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=UTC)
