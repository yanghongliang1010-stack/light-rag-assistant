# =============================================================================
# QA Core 模块说明：backend/app/operational_observability.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""P2.5 安全运行时间序列、告警与改进候选闭环。

只持久化固定维度、固定指标、固定原因码及安全 UUID/版本引用。它不接收问题、
回答、Prompt、工具参数、业务值或自由文本，也不会自动修改评测基线或发布状态。
"""

from __future__ import annotations

import os
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from threading import Lock
from typing import Iterable, Protocol
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.engine.url import make_url

from app import import_models  # noqa: F401
from app.import_models import (
    operational_alert,
    operational_improvement_candidate,
    operational_metric_point,
)
from app.runtime_reliability import create_runtime_engine
from app.settings import load_dotenv

OBSERVABILITY_CONTRACT_VERSION = "operational-observability-v1"
DIMENSION_TYPES = frozenset({"agent", "workflow", "tool", "release", "system"})
METRIC_KEYS = frozenset(
    {
        "run_count",
        "failure_count",
        "degraded_count",
        "step_count",
        "tool_call_count",
        "tool_failure_count",
        "feedback_helpful",
        "feedback_needs_improvement",
        "release_health_passed",
        "release_health_failed",
    }
)
SOURCE_KINDS = frozenset({"agent_run", "feedback", "release_health"})
ALERT_RULE_ERROR_BUDGET = "ERROR_BUDGET_EXHAUSTED"
ALERT_RULE_RELEASE_HEALTH = "RELEASE_HEALTH_FAILED"
ALERT_RULES = frozenset({ALERT_RULE_ERROR_BUDGET, ALERT_RULE_RELEASE_HEALTH})
ALERT_STATUSES = frozenset({"open", "acknowledged", "recovered"})
IMPROVEMENT_STATUSES = frozenset(
    {"proposed", "approved_for_evaluation", "included_in_baseline", "dismissed"}
)
IMPROVEMENT_CATEGORIES = frozenset(
    {"answer_quality", "routing", "evidence", "data_freshness", "ui", "other", "release_health"}
)
ERROR_BUDGET_MIN_SAMPLES = 3
ERROR_BUDGET_FAILURE_RATE = 0.2


class OperationalObservabilityError(ValueError):
    """安全时间序列的字段、状态或并发条件不成立。"""


@dataclass(frozen=True)
class OperationalTrendPoint:
    observed_hour: datetime
    metric_key: str
    metric_value: int


@dataclass(frozen=True)
class OperationalAlert:
    alert_id: str
    alert_key: str
    dimension_type: str
    dimension_key: str
    rule_key: str
    severity: str
    status: str
    occurrence_count: int
    first_seen_at: datetime
    last_seen_at: datetime
    recovered_at: datetime | None
    acknowledged_by_username: str | None
    row_version: int


@dataclass(frozen=True)
class ImprovementCandidate:
    candidate_id: str
    source_kind: str
    source_ref: str
    category: str
    regression_tag: str
    release_risk: str
    status: str
    approved_by_username: str | None
    baseline_ref: str | None
    row_version: int
    created_at: datetime
    updated_at: datetime


class OperationalObservabilityStore(Protocol):
    persistence: str

    def record_feedback(
        self, *, feedback_id: str, feedback_kind: str, category: str
    ) -> ImprovementCandidate | None: ...

    def record_release_health(
        self, *, release_id: str, healthy: bool
    ) -> ImprovementCandidate | None: ...

    def trend(
        self, *, dimension_type: str, dimension_key: str, hours: int
    ) -> tuple[OperationalTrendPoint, ...]: ...

    def evaluate_error_budget(self, *, hours: int) -> tuple[OperationalAlert, ...]: ...

    def list_alerts(
        self, *, status: str | None = None, limit: int = 100
    ) -> tuple[OperationalAlert, ...]: ...

    def acknowledge_alert(
        self, *, alert_id: str, actor_username: str, expected_row_version: int
    ) -> OperationalAlert: ...

    def list_improvements(
        self, *, status: str | None = None, limit: int = 100
    ) -> tuple[ImprovementCandidate, ...]: ...

    def transition_improvement(
        self,
        *,
        candidate_id: str,
        action: str,
        actor_username: str,
        expected_row_version: int,
        baseline_ref: str | None = None,
    ) -> ImprovementCandidate: ...


def record_agent_run_metrics(
    connection: Connection,
    *,
    workflow_key: str,
    execution_agent_key: str,
    run_state: str,
    degraded: bool,
    steps: Iterable[dict[str, object]],
    observed_at: datetime,
) -> None:
    """与 `agent_run` 同事务记录安全计数；不保存 run_id 或步骤参数。"""
    _validate_dimension("workflow", workflow_key)
    _validate_dimension("agent", execution_agent_key)
    _insert_metric(
        connection,
        observed_at=observed_at,
        dimension_type="workflow",
        dimension_key=workflow_key,
        metric_key="run_count",
        source_kind="agent_run",
    )
    _insert_metric(
        connection,
        observed_at=observed_at,
        dimension_type="agent",
        dimension_key=execution_agent_key,
        metric_key="run_count",
        source_kind="agent_run",
    )
    if run_state == "failed":
        for dimension_type, dimension_key in (
            ("workflow", workflow_key),
            ("agent", execution_agent_key),
        ):
            _insert_metric(
                connection,
                observed_at=observed_at,
                dimension_type=dimension_type,
                dimension_key=dimension_key,
                metric_key="failure_count",
                source_kind="agent_run",
            )
    if degraded:
        for dimension_type, dimension_key in (
            ("workflow", workflow_key),
            ("agent", execution_agent_key),
        ):
            _insert_metric(
                connection,
                observed_at=observed_at,
                dimension_type=dimension_type,
                dimension_key=dimension_key,
                metric_key="degraded_count",
                source_kind="agent_run",
            )
    for step in steps:
        agent_key = step.get("agent_key")
        if not isinstance(agent_key, str):
            continue
        _validate_dimension("agent", agent_key)
        _insert_metric(
            connection,
            observed_at=observed_at,
            dimension_type="agent",
            dimension_key=agent_key,
            metric_key="step_count",
            source_kind="agent_run",
        )
        state = step.get("status")
        if isinstance(state, str) and state not in {"completed", "succeeded", "ok"}:
            _insert_metric(
                connection,
                observed_at=observed_at,
                dimension_type="agent",
                dimension_key=agent_key,
                metric_key="failure_count",
                source_kind="agent_run",
            )
        tool_name = step.get("tool_name")
        if isinstance(tool_name, str) and tool_name:
            _validate_dimension("tool", tool_name)
            _insert_metric(
                connection,
                observed_at=observed_at,
                dimension_type="tool",
                dimension_key=tool_name,
                metric_key="tool_call_count",
                source_kind="agent_run",
            )
            if isinstance(state, str) and state not in {"completed", "succeeded", "ok"}:
                _insert_metric(
                    connection,
                    observed_at=observed_at,
                    dimension_type="tool",
                    dimension_key=tool_name,
                    metric_key="tool_failure_count",
                    source_kind="agent_run",
                )


class InMemoryOperationalObservabilityStore:
    """公开合成或未配置 PostgreSQL 时的易失实现，不伪装持久化。"""

    persistence = "mock_ephemeral"

    def __init__(self) -> None:
        self._metrics: list[dict[str, object]] = []
        self._alerts: dict[str, OperationalAlert] = {}
        self._improvements: dict[str, ImprovementCandidate] = {}
        self._lock = Lock()

    def record_feedback(
        self, *, feedback_id: str, feedback_kind: str, category: str
    ) -> ImprovementCandidate | None:
        now = datetime.now(UTC)
        metric_key = (
            "feedback_helpful" if feedback_kind == "helpful" else "feedback_needs_improvement"
        )
        with self._lock:
            self._metrics.append(
                _metric_values(
                    observed_at=now,
                    dimension_type="system",
                    dimension_key="feedback",
                    metric_key=metric_key,
                    source_kind="feedback",
                )
            )
            if feedback_kind != "needs_improvement":
                return None
            existing = self._find_improvement_locked("feedback", feedback_id)
            if existing is not None:
                return existing
            candidate = _new_improvement(
                source_kind="feedback", source_ref=feedback_id, category=category, now=now
            )
            self._improvements[candidate.candidate_id] = candidate
            return candidate

    def record_release_health(
        self, *, release_id: str, healthy: bool
    ) -> ImprovementCandidate | None:
        now = datetime.now(UTC)
        with self._lock:
            self._metrics.append(
                _metric_values(
                    observed_at=now,
                    dimension_type="release",
                    dimension_key=release_id,
                    metric_key="release_health_passed" if healthy else "release_health_failed",
                    source_kind="release_health",
                )
            )
            if healthy:
                self._recover_alert_locked("release", release_id, ALERT_RULE_RELEASE_HEALTH, now)
                return None
            self._open_alert_locked("release", release_id, ALERT_RULE_RELEASE_HEALTH, "P1", now)
            existing = self._find_improvement_locked("release_health", release_id)
            if existing is not None:
                return existing
            candidate = _new_improvement(
                source_kind="release_health",
                source_ref=release_id,
                category="release_health",
                now=now,
            )
            self._improvements[candidate.candidate_id] = candidate
            return candidate

    def trend(
        self, *, dimension_type: str, dimension_key: str, hours: int
    ) -> tuple[OperationalTrendPoint, ...]:
        _validate_dimension(dimension_type, dimension_key)
        cutoff = datetime.now(UTC) - timedelta(hours=_validate_hours(hours))
        with self._lock:
            return _aggregate_trend(
                item
                for item in self._metrics
                if item["dimension_type"] == dimension_type
                and item["dimension_key"] == dimension_key
                and item["observed_at"] >= cutoff
            )

    def evaluate_error_budget(self, *, hours: int) -> tuple[OperationalAlert, ...]:
        cutoff = datetime.now(UTC) - timedelta(hours=_validate_hours(hours))
        now = datetime.now(UTC)
        with self._lock:
            grouped = _error_budget_groups(
                item for item in self._metrics if item["observed_at"] >= cutoff
            )
            breached = set()
            for dimension_type, dimension_key, total, failures in grouped:
                if (
                    total >= ERROR_BUDGET_MIN_SAMPLES
                    and failures / total > ERROR_BUDGET_FAILURE_RATE
                ):
                    breached.add((dimension_type, dimension_key))
                    self._open_alert_locked(
                        dimension_type, dimension_key, ALERT_RULE_ERROR_BUDGET, "P2", now
                    )
            for alert in list(self._alerts.values()):
                if (
                    alert.rule_key == ALERT_RULE_ERROR_BUDGET
                    and alert.status != "recovered"
                    and (alert.dimension_type, alert.dimension_key) not in breached
                ):
                    self._recover_alert_locked(
                        alert.dimension_type, alert.dimension_key, alert.rule_key, now
                    )
            return tuple(
                sorted(
                    (item for item in self._alerts.values() if item.status != "recovered"),
                    key=lambda item: item.last_seen_at,
                    reverse=True,
                )
            )

    def list_alerts(
        self, *, status: str | None = None, limit: int = 100
    ) -> tuple[OperationalAlert, ...]:
        _validate_list(status=status, limit=limit, valid=ALERT_STATUSES)
        with self._lock:
            return tuple(
                sorted(
                    (
                        item
                        for item in self._alerts.values()
                        if status is None or item.status == status
                    ),
                    key=lambda item: item.last_seen_at,
                    reverse=True,
                )[:limit]
            )

    def acknowledge_alert(
        self, *, alert_id: str, actor_username: str, expected_row_version: int
    ) -> OperationalAlert:
        _validate_actor(actor_username)
        with self._lock:
            alert = self._alerts.get(alert_id)
            if alert is None:
                raise OperationalObservabilityError("OBSERVABILITY_ALERT_NOT_FOUND")
            if alert.row_version != expected_row_version:
                raise OperationalObservabilityError("OBSERVABILITY_OPTIMISTIC_CONFLICT")
            if alert.status == "recovered":
                raise OperationalObservabilityError("OBSERVABILITY_ALERT_RECOVERED")
            updated = replace(
                alert,
                status="acknowledged",
                acknowledged_by_username=actor_username,
                row_version=alert.row_version + 1,
            )
            self._alerts[alert_id] = updated
            return updated

    def list_improvements(
        self, *, status: str | None = None, limit: int = 100
    ) -> tuple[ImprovementCandidate, ...]:
        _validate_list(status=status, limit=limit, valid=IMPROVEMENT_STATUSES)
        with self._lock:
            return tuple(
                sorted(
                    (
                        item
                        for item in self._improvements.values()
                        if status is None or item.status == status
                    ),
                    key=lambda item: item.updated_at,
                    reverse=True,
                )[:limit]
            )

    def transition_improvement(self, **kwargs) -> ImprovementCandidate:
        candidate, action, actor_username, expected_row_version, baseline_ref = (
            _validate_transition(kwargs)
        )
        with self._lock:
            current = self._improvements.get(candidate)
            if current is None:
                raise OperationalObservabilityError("OBSERVABILITY_IMPROVEMENT_NOT_FOUND")
            if current.row_version != expected_row_version:
                raise OperationalObservabilityError("OBSERVABILITY_OPTIMISTIC_CONFLICT")
            updated = _transition_candidate(
                current, action=action, actor_username=actor_username, baseline_ref=baseline_ref
            )
            self._improvements[candidate] = updated
            return updated

    def _open_alert_locked(
        self, dimension_type: str, dimension_key: str, rule_key: str, severity: str, now: datetime
    ) -> OperationalAlert:
        key = _alert_key(dimension_type, dimension_key, rule_key)
        current = next((item for item in self._alerts.values() if item.alert_key == key), None)
        if current is None:
            current = OperationalAlert(
                alert_id=str(uuid4()),
                alert_key=key,
                dimension_type=dimension_type,
                dimension_key=dimension_key,
                rule_key=rule_key,
                severity=severity,
                status="open",
                occurrence_count=1,
                first_seen_at=now,
                last_seen_at=now,
                recovered_at=None,
                acknowledged_by_username=None,
                row_version=1,
            )
        else:
            current = replace(
                current,
                severity=severity,
                status="open",
                occurrence_count=current.occurrence_count + 1,
                last_seen_at=now,
                recovered_at=None,
                row_version=current.row_version + 1,
            )
        self._alerts[current.alert_id] = current
        return current

    def _recover_alert_locked(
        self, dimension_type: str, dimension_key: str, rule_key: str, now: datetime
    ) -> None:
        key = _alert_key(dimension_type, dimension_key, rule_key)
        for alert_id, alert in self._alerts.items():
            if alert.alert_key == key and alert.status != "recovered":
                self._alerts[alert_id] = replace(
                    alert,
                    status="recovered",
                    recovered_at=now,
                    last_seen_at=now,
                    row_version=alert.row_version + 1,
                )

    def _find_improvement_locked(
        self, source_kind: str, source_ref: str
    ) -> ImprovementCandidate | None:
        return next(
            (
                item
                for item in self._improvements.values()
                if item.source_kind == source_kind and item.source_ref == source_ref
            ),
            None,
        )


class SqlOperationalObservabilityStore:
    """PostgreSQL/P2 运行时的安全时间序列存储；测试可用 SQLite 验证 SQL 合同。"""

    persistence = "postgresql_persisted"

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def record_feedback(
        self, *, feedback_id: str, feedback_kind: str, category: str
    ) -> ImprovementCandidate | None:
        _validate_feedback(feedback_id=feedback_id, feedback_kind=feedback_kind, category=category)
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            _insert_metric(
                connection,
                observed_at=now,
                dimension_type="system",
                dimension_key="feedback",
                metric_key="feedback_helpful"
                if feedback_kind == "helpful"
                else "feedback_needs_improvement",
                source_kind="feedback",
            )
            if feedback_kind != "needs_improvement":
                return None
            return self._insert_improvement_locked(
                connection,
                source_kind="feedback",
                source_ref=feedback_id,
                category=category,
                now=now,
            )

    def record_release_health(
        self, *, release_id: str, healthy: bool
    ) -> ImprovementCandidate | None:
        _validate_dimension("release", release_id)
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            _insert_metric(
                connection,
                observed_at=now,
                dimension_type="release",
                dimension_key=release_id,
                metric_key="release_health_passed" if healthy else "release_health_failed",
                source_kind="release_health",
            )
            if healthy:
                self._recover_alert_locked(
                    connection,
                    dimension_type="release",
                    dimension_key=release_id,
                    rule_key=ALERT_RULE_RELEASE_HEALTH,
                    now=now,
                )
                return None
            self._open_alert_locked(
                connection,
                dimension_type="release",
                dimension_key=release_id,
                rule_key=ALERT_RULE_RELEASE_HEALTH,
                severity="P1",
                now=now,
            )
            return self._insert_improvement_locked(
                connection,
                source_kind="release_health",
                source_ref=release_id,
                category="release_health",
                now=now,
            )

    def trend(
        self, *, dimension_type: str, dimension_key: str, hours: int
    ) -> tuple[OperationalTrendPoint, ...]:
        _validate_dimension(dimension_type, dimension_key)
        cutoff = datetime.now(UTC) - timedelta(hours=_validate_hours(hours))
        with self.engine.connect() as connection:
            rows = (
                connection.execute(
                    select(operational_metric_point)
                    .where(
                        operational_metric_point.c.dimension_type == dimension_type,
                        operational_metric_point.c.dimension_key == dimension_key,
                        operational_metric_point.c.observed_at >= cutoff,
                    )
                    .order_by(operational_metric_point.c.observed_at)
                    .limit(5_000)
                )
                .mappings()
                .all()
            )
        return _aggregate_trend(rows)

    def evaluate_error_budget(self, *, hours: int) -> tuple[OperationalAlert, ...]:
        cutoff = datetime.now(UTC) - timedelta(hours=_validate_hours(hours))
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            rows = (
                connection.execute(
                    select(operational_metric_point)
                    .where(operational_metric_point.c.observed_at >= cutoff)
                    .limit(10_000)
                )
                .mappings()
                .all()
            )
            breached: set[tuple[str, str]] = set()
            for dimension_type, dimension_key, total, failures in _error_budget_groups(rows):
                if (
                    total >= ERROR_BUDGET_MIN_SAMPLES
                    and failures / total > ERROR_BUDGET_FAILURE_RATE
                ):
                    breached.add((dimension_type, dimension_key))
                    self._open_alert_locked(
                        connection,
                        dimension_type=dimension_type,
                        dimension_key=dimension_key,
                        rule_key=ALERT_RULE_ERROR_BUDGET,
                        severity="P2",
                        now=now,
                    )
            alerts = (
                connection.execute(
                    select(operational_alert).where(
                        operational_alert.c.rule_key == ALERT_RULE_ERROR_BUDGET,
                        operational_alert.c.status != "recovered",
                    )
                )
                .mappings()
                .all()
            )
            for alert in alerts:
                if (str(alert["dimension_type"]), str(alert["dimension_key"])) not in breached:
                    self._recover_alert_locked(
                        connection,
                        dimension_type=str(alert["dimension_type"]),
                        dimension_key=str(alert["dimension_key"]),
                        rule_key=ALERT_RULE_ERROR_BUDGET,
                        now=now,
                    )
        return self.list_alerts(status=None, limit=100)

    def list_alerts(
        self, *, status: str | None = None, limit: int = 100
    ) -> tuple[OperationalAlert, ...]:
        _validate_list(status=status, limit=limit, valid=ALERT_STATUSES)
        statement = (
            select(operational_alert).order_by(operational_alert.c.last_seen_at.desc()).limit(limit)
        )
        if status is not None:
            statement = statement.where(operational_alert.c.status == status)
        with self.engine.connect() as connection:
            rows = connection.execute(statement).mappings().all()
        return tuple(_alert_from_row(row) for row in rows)

    def acknowledge_alert(
        self, *, alert_id: str, actor_username: str, expected_row_version: int
    ) -> OperationalAlert:
        _validate_actor(actor_username)
        with self.engine.begin() as connection:
            row = (
                connection.execute(
                    select(operational_alert).where(operational_alert.c.alert_id == alert_id)
                )
                .mappings()
                .first()
            )
            if row is None:
                raise OperationalObservabilityError("OBSERVABILITY_ALERT_NOT_FOUND")
            if int(row["row_version"]) != expected_row_version:
                raise OperationalObservabilityError("OBSERVABILITY_OPTIMISTIC_CONFLICT")
            if row["status"] == "recovered":
                raise OperationalObservabilityError("OBSERVABILITY_ALERT_RECOVERED")
            connection.execute(
                operational_alert.update()
                .where(
                    operational_alert.c.alert_id == alert_id,
                    operational_alert.c.row_version == expected_row_version,
                )
                .values(
                    status="acknowledged",
                    acknowledged_by_username=actor_username,
                    row_version=expected_row_version + 1,
                )
            )
        return next(item for item in self.list_alerts(limit=100) if item.alert_id == alert_id)

    def list_improvements(
        self, *, status: str | None = None, limit: int = 100
    ) -> tuple[ImprovementCandidate, ...]:
        _validate_list(status=status, limit=limit, valid=IMPROVEMENT_STATUSES)
        statement = (
            select(operational_improvement_candidate)
            .order_by(operational_improvement_candidate.c.updated_at.desc())
            .limit(limit)
        )
        if status is not None:
            statement = statement.where(operational_improvement_candidate.c.status == status)
        with self.engine.connect() as connection:
            rows = connection.execute(statement).mappings().all()
        return tuple(_improvement_from_row(row) for row in rows)

    def transition_improvement(self, **kwargs) -> ImprovementCandidate:
        candidate_id, action, actor_username, expected_row_version, baseline_ref = (
            _validate_transition(kwargs)
        )
        with self.engine.begin() as connection:
            row = (
                connection.execute(
                    select(operational_improvement_candidate).where(
                        operational_improvement_candidate.c.candidate_id == candidate_id
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                raise OperationalObservabilityError("OBSERVABILITY_IMPROVEMENT_NOT_FOUND")
            current = _improvement_from_row(row)
            if current.row_version != expected_row_version:
                raise OperationalObservabilityError("OBSERVABILITY_OPTIMISTIC_CONFLICT")
            updated = _transition_candidate(
                current, action=action, actor_username=actor_username, baseline_ref=baseline_ref
            )
            connection.execute(
                operational_improvement_candidate.update()
                .where(
                    operational_improvement_candidate.c.candidate_id == candidate_id,
                    operational_improvement_candidate.c.row_version == expected_row_version,
                )
                .values(
                    status=updated.status,
                    approved_by_username=updated.approved_by_username,
                    baseline_ref=updated.baseline_ref,
                    row_version=updated.row_version,
                    updated_at=updated.updated_at,
                )
            )
        return updated

    def _insert_improvement_locked(
        self,
        connection: Connection,
        *,
        source_kind: str,
        source_ref: str,
        category: str,
        now: datetime,
    ) -> ImprovementCandidate:
        existing = (
            connection.execute(
                select(operational_improvement_candidate).where(
                    operational_improvement_candidate.c.source_kind == source_kind,
                    operational_improvement_candidate.c.source_ref == source_ref,
                )
            )
            .mappings()
            .first()
        )
        if existing is not None:
            return _improvement_from_row(existing)
        candidate = _new_improvement(
            source_kind=source_kind, source_ref=source_ref, category=category, now=now
        )
        connection.execute(operational_improvement_candidate.insert().values(**candidate.__dict__))
        return candidate

    def _open_alert_locked(
        self,
        connection: Connection,
        *,
        dimension_type: str,
        dimension_key: str,
        rule_key: str,
        severity: str,
        now: datetime,
    ) -> None:
        key = _alert_key(dimension_type, dimension_key, rule_key)
        row = (
            connection.execute(
                select(operational_alert).where(operational_alert.c.alert_key == key)
            )
            .mappings()
            .first()
        )
        if row is None:
            connection.execute(
                operational_alert.insert().values(
                    alert_id=str(uuid4()),
                    alert_key=key,
                    dimension_type=dimension_type,
                    dimension_key=dimension_key,
                    rule_key=rule_key,
                    severity=severity,
                    status="open",
                    occurrence_count=1,
                    first_seen_at=now,
                    last_seen_at=now,
                    recovered_at=None,
                    acknowledged_by_username=None,
                    row_version=1,
                )
            )
            return
        connection.execute(
            operational_alert.update()
            .where(operational_alert.c.alert_id == row["alert_id"])
            .values(
                severity=severity,
                status="open",
                occurrence_count=int(row["occurrence_count"]) + 1,
                last_seen_at=now,
                recovered_at=None,
                row_version=int(row["row_version"]) + 1,
            )
        )

    def _recover_alert_locked(
        self,
        connection: Connection,
        *,
        dimension_type: str,
        dimension_key: str,
        rule_key: str,
        now: datetime,
    ) -> None:
        connection.execute(
            operational_alert.update()
            .where(
                operational_alert.c.alert_key
                == _alert_key(dimension_type, dimension_key, rule_key),
                operational_alert.c.status != "recovered",
            )
            .values(
                status="recovered",
                recovered_at=now,
                last_seen_at=now,
                row_version=operational_alert.c.row_version + 1,
            )
        )


def store_from_environment() -> OperationalObservabilityStore:
    """只在 PostgreSQL 环境声明持久化；其他环境用明确的易失实现。"""
    load_dotenv()
    if os.getenv("QA_CORE_TESTING", "false").strip().lower() == "true":
        return InMemoryOperationalObservabilityStore()
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    if not database_url:
        return InMemoryOperationalObservabilityStore()
    if not make_url(database_url).drivername.startswith("postgresql"):
        raise RuntimeError("OBSERVABILITY_PERSISTENCE_REQUIRES_POSTGRESQL")
    return SqlOperationalObservabilityStore(create_runtime_engine(database_url))


def _insert_metric(
    connection: Connection,
    *,
    observed_at: datetime,
    dimension_type: str,
    dimension_key: str,
    metric_key: str,
    source_kind: str,
) -> None:
    _validate_dimension(dimension_type, dimension_key)
    if metric_key not in METRIC_KEYS or source_kind not in SOURCE_KINDS:
        raise OperationalObservabilityError("OBSERVABILITY_METRIC_INVALID")
    connection.execute(
        operational_metric_point.insert().values(
            point_id=str(uuid4()),
            observed_at=_as_utc(observed_at),
            dimension_type=dimension_type,
            dimension_key=dimension_key,
            metric_key=metric_key,
            metric_value=1,
            source_kind=source_kind,
        )
    )


def _metric_values(**kwargs: object) -> dict[str, object]:
    observed_at = kwargs["observed_at"]
    dimension_type = kwargs["dimension_type"]
    dimension_key = kwargs["dimension_key"]
    metric_key = kwargs["metric_key"]
    source_kind = kwargs["source_kind"]
    if not all(
        isinstance(item, str) for item in (dimension_type, dimension_key, metric_key, source_kind)
    ):
        raise OperationalObservabilityError("OBSERVABILITY_METRIC_INVALID")
    _validate_dimension(dimension_type, dimension_key)
    if (
        metric_key not in METRIC_KEYS
        or source_kind not in SOURCE_KINDS
        or not isinstance(observed_at, datetime)
    ):
        raise OperationalObservabilityError("OBSERVABILITY_METRIC_INVALID")
    return {
        "observed_at": _as_utc(observed_at),
        "dimension_type": dimension_type,
        "dimension_key": dimension_key,
        "metric_key": metric_key,
        "metric_value": 1,
        "source_kind": source_kind,
    }


def _aggregate_trend(rows: Iterable[object]) -> tuple[OperationalTrendPoint, ...]:
    grouped: defaultdict[tuple[datetime, str], int] = defaultdict(int)
    for row in rows:
        observed_at = row["observed_at"]  # type: ignore[index]
        metric_key = row["metric_key"]  # type: ignore[index]
        value = row["metric_value"]  # type: ignore[index]
        if not isinstance(observed_at, datetime) or not isinstance(metric_key, str):
            continue
        hour = _as_utc(observed_at).replace(minute=0, second=0, microsecond=0)
        grouped[(hour, metric_key)] += int(value)
    return tuple(
        OperationalTrendPoint(observed_hour=hour, metric_key=metric_key, metric_value=value)
        for (hour, metric_key), value in sorted(grouped.items())
    )


def _error_budget_groups(rows: Iterable[object]) -> tuple[tuple[str, str, int, int], ...]:
    totals: defaultdict[tuple[str, str], int] = defaultdict(int)
    failures: defaultdict[tuple[str, str], int] = defaultdict(int)
    for row in rows:
        dimension_type = row["dimension_type"]  # type: ignore[index]
        dimension_key = row["dimension_key"]  # type: ignore[index]
        metric_key = row["metric_key"]  # type: ignore[index]
        value = int(row["metric_value"])  # type: ignore[index]
        if not isinstance(dimension_type, str) or not isinstance(dimension_key, str):
            continue
        key = (dimension_type, dimension_key)
        if metric_key in {"run_count", "step_count", "tool_call_count"}:
            totals[key] += value
        elif metric_key in {"failure_count", "tool_failure_count"}:
            failures[key] += value
    return tuple(
        (dimension_type, dimension_key, total, failures[(dimension_type, dimension_key)])
        for (dimension_type, dimension_key), total in sorted(totals.items())
    )


def _new_improvement(
    *, source_kind: str, source_ref: str, category: str, now: datetime
) -> ImprovementCandidate:
    if source_kind not in {"feedback", "release_health"} or category not in IMPROVEMENT_CATEGORIES:
        raise OperationalObservabilityError("OBSERVABILITY_IMPROVEMENT_INVALID")
    risk = "high" if category in {"evidence", "data_freshness", "release_health"} else "medium"
    return ImprovementCandidate(
        candidate_id=str(uuid4()),
        source_kind=source_kind,
        source_ref=source_ref,
        category=category,
        regression_tag=f"regression-{category}",
        release_risk=risk,
        status="proposed",
        approved_by_username=None,
        baseline_ref=None,
        row_version=1,
        created_at=now,
        updated_at=now,
    )


def _transition_candidate(
    current: ImprovementCandidate, *, action: str, actor_username: str, baseline_ref: str | None
) -> ImprovementCandidate:
    _validate_actor(actor_username)
    now = datetime.now(UTC)
    if action == "approve":
        if current.status != "proposed":
            raise OperationalObservabilityError("OBSERVABILITY_IMPROVEMENT_STATE_INVALID")
        return replace(
            current,
            status="approved_for_evaluation",
            approved_by_username=actor_username,
            row_version=current.row_version + 1,
            updated_at=now,
        )
    if action == "dismiss":
        if current.status not in {"proposed", "approved_for_evaluation"}:
            raise OperationalObservabilityError("OBSERVABILITY_IMPROVEMENT_STATE_INVALID")
        return replace(
            current,
            status="dismissed",
            approved_by_username=actor_username,
            row_version=current.row_version + 1,
            updated_at=now,
        )
    if action == "include_in_baseline":
        if (
            current.status != "approved_for_evaluation"
            or not baseline_ref
            or not baseline_ref.startswith("eval-")
        ):
            raise OperationalObservabilityError("OBSERVABILITY_BASELINE_CONFIRMATION_REQUIRED")
        return replace(
            current,
            status="included_in_baseline",
            approved_by_username=actor_username,
            baseline_ref=baseline_ref,
            row_version=current.row_version + 1,
            updated_at=now,
        )
    raise OperationalObservabilityError("OBSERVABILITY_IMPROVEMENT_ACTION_INVALID")


def _validate_transition(values: dict) -> tuple[str, str, str, int, str | None]:
    candidate_id = values.get("candidate_id")
    action = values.get("action")
    actor_username = values.get("actor_username")
    expected_row_version = values.get("expected_row_version")
    baseline_ref = values.get("baseline_ref")
    if not isinstance(candidate_id, str) or len(candidate_id) > 36:
        raise OperationalObservabilityError("OBSERVABILITY_IMPROVEMENT_NOT_FOUND")
    if not isinstance(action, str):
        raise OperationalObservabilityError("OBSERVABILITY_IMPROVEMENT_ACTION_INVALID")
    _validate_actor(actor_username)
    if not isinstance(expected_row_version, int) or expected_row_version < 1:
        raise OperationalObservabilityError("OBSERVABILITY_OPTIMISTIC_CONFLICT")
    if baseline_ref is not None and (not isinstance(baseline_ref, str) or len(baseline_ref) > 96):
        raise OperationalObservabilityError("OBSERVABILITY_BASELINE_CONFIRMATION_REQUIRED")
    return candidate_id, action, actor_username, expected_row_version, baseline_ref


def _validate_feedback(*, feedback_id: str, feedback_kind: str, category: str) -> None:
    if (
        not feedback_id
        or len(feedback_id) > 36
        or feedback_kind not in {"helpful", "needs_improvement"}
        or category not in IMPROVEMENT_CATEGORIES
    ):
        raise OperationalObservabilityError("OBSERVABILITY_FEEDBACK_INVALID")


def _validate_dimension(dimension_type: str, dimension_key: str) -> None:
    if dimension_type not in DIMENSION_TYPES or not dimension_key or len(dimension_key) > 64:
        raise OperationalObservabilityError("OBSERVABILITY_DIMENSION_INVALID")


def _validate_hours(hours: int) -> int:
    if not isinstance(hours, int) or not 1 <= hours <= 24 * 30:
        raise OperationalObservabilityError("OBSERVABILITY_HOURS_INVALID")
    return hours


def _validate_list(*, status: str | None, limit: int, valid: frozenset[str]) -> None:
    if status is not None and status not in valid:
        raise OperationalObservabilityError("OBSERVABILITY_STATUS_INVALID")
    if not isinstance(limit, int) or not 1 <= limit <= 100:
        raise OperationalObservabilityError("OBSERVABILITY_LIMIT_INVALID")


def _validate_actor(actor_username: object) -> None:
    if not isinstance(actor_username, str) or not actor_username or len(actor_username) > 64:
        raise OperationalObservabilityError("OBSERVABILITY_ACTOR_INVALID")


def _alert_key(dimension_type: str, dimension_key: str, rule_key: str) -> str:
    if rule_key not in ALERT_RULES:
        raise OperationalObservabilityError("OBSERVABILITY_ALERT_INVALID")
    return (
        "alert-" + sha256(f"{dimension_type}|{dimension_key}|{rule_key}".encode()).hexdigest()[:24]
    )


def _alert_from_row(row) -> OperationalAlert:
    return OperationalAlert(
        alert_id=str(row["alert_id"]),
        alert_key=str(row["alert_key"]),
        dimension_type=str(row["dimension_type"]),
        dimension_key=str(row["dimension_key"]),
        rule_key=str(row["rule_key"]),
        severity=str(row["severity"]),
        status=str(row["status"]),
        occurrence_count=int(row["occurrence_count"]),
        first_seen_at=_as_utc(row["first_seen_at"]),
        last_seen_at=_as_utc(row["last_seen_at"]),
        recovered_at=_as_utc(row["recovered_at"]) if row["recovered_at"] else None,
        acknowledged_by_username=(
            str(row["acknowledged_by_username"]) if row["acknowledged_by_username"] else None
        ),
        row_version=int(row["row_version"]),
    )


def _improvement_from_row(row) -> ImprovementCandidate:
    return ImprovementCandidate(
        candidate_id=str(row["candidate_id"]),
        source_kind=str(row["source_kind"]),
        source_ref=str(row["source_ref"]),
        category=str(row["category"]),
        regression_tag=str(row["regression_tag"]),
        release_risk=str(row["release_risk"]),
        status=str(row["status"]),
        approved_by_username=(
            str(row["approved_by_username"]) if row["approved_by_username"] else None
        ),
        baseline_ref=str(row["baseline_ref"]) if row["baseline_ref"] else None,
        row_version=int(row["row_version"]),
        created_at=_as_utc(row["created_at"]),
        updated_at=_as_utc(row["updated_at"]),
    )


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
