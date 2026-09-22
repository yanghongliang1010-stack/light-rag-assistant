# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0028_operational_observability.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Persist safe operational metric points, deduplicated alerts and improvement candidates.

Revision ID: 0028_operational_observability
Revises: 0027_agent_lifecycle_effective_from
Create Date: 2026-09-14
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0028_operational_observability"
down_revision = "0027_agent_lifecycle_effective_from"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "operational_metric_point",
        sa.Column("point_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dimension_type", sa.String(length=16), nullable=False),
        sa.Column("dimension_key", sa.String(length=64), nullable=False),
        sa.Column("metric_key", sa.String(length=48), nullable=False),
        sa.Column("metric_value", sa.Integer(), nullable=False),
        sa.Column("source_kind", sa.String(length=24), nullable=False),
        sa.CheckConstraint(
            "dimension_type IN ('agent', 'workflow', 'tool', 'release', 'system')",
            name="ck_operational_metric_dimension_type",
        ),
        sa.CheckConstraint(
            "metric_key IN ('run_count', 'failure_count', 'degraded_count', 'step_count', 'tool_call_count', 'tool_failure_count', 'feedback_helpful', 'feedback_needs_improvement', 'release_health_passed', 'release_health_failed')",
            name="ck_operational_metric_key",
        ),
        sa.CheckConstraint("metric_value >= 0", name="ck_operational_metric_value"),
        sa.CheckConstraint(
            "source_kind IN ('agent_run', 'feedback', 'release_health')",
            name="ck_operational_metric_source_kind",
        ),
    )
    op.create_index(
        "ix_operational_metric_dimension_time",
        "operational_metric_point",
        ["dimension_type", "dimension_key", "observed_at"],
    )
    op.create_table(
        "operational_alert",
        sa.Column("alert_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("alert_key", sa.String(length=96), nullable=False, unique=True),
        sa.Column("dimension_type", sa.String(length=16), nullable=False),
        sa.Column("dimension_key", sa.String(length=64), nullable=False),
        sa.Column("rule_key", sa.String(length=48), nullable=False),
        sa.Column("severity", sa.String(length=8), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("occurrence_count", sa.Integer(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recovered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_by_username", sa.String(length=64), nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "dimension_type IN ('agent', 'workflow', 'tool', 'release', 'system')",
            name="ck_operational_alert_dimension_type",
        ),
        sa.CheckConstraint(
            "rule_key IN ('ERROR_BUDGET_EXHAUSTED', 'RELEASE_HEALTH_FAILED')",
            name="ck_operational_alert_rule_key",
        ),
        sa.CheckConstraint("severity IN ('P1', 'P2', 'P3')", name="ck_operational_alert_severity"),
        sa.CheckConstraint(
            "status IN ('open', 'acknowledged', 'recovered')", name="ck_operational_alert_status"
        ),
        sa.CheckConstraint("occurrence_count >= 1", name="ck_operational_alert_occurrence"),
    )
    op.create_index(
        "ix_operational_alert_status_seen", "operational_alert", ["status", "last_seen_at"]
    )
    op.create_table(
        "operational_improvement_candidate",
        sa.Column("candidate_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("source_kind", sa.String(length=24), nullable=False),
        sa.Column("source_ref", sa.String(length=96), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("regression_tag", sa.String(length=64), nullable=False),
        sa.Column("release_risk", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("approved_by_username", sa.String(length=64), nullable=True),
        sa.Column("baseline_ref", sa.String(length=96), nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "source_kind IN ('feedback', 'release_health', 'manual')",
            name="ck_operational_improvement_source_kind",
        ),
        sa.CheckConstraint(
            "category IN ('answer_quality', 'routing', 'evidence', 'data_freshness', 'ui', 'other', 'release_health')",
            name="ck_operational_improvement_category",
        ),
        sa.CheckConstraint(
            "release_risk IN ('low', 'medium', 'high')",
            name="ck_operational_improvement_release_risk",
        ),
        sa.CheckConstraint(
            "status IN ('proposed', 'approved_for_evaluation', 'included_in_baseline', 'dismissed')",
            name="ck_operational_improvement_status",
        ),
        sa.UniqueConstraint("source_kind", "source_ref", name="uq_operational_improvement_source"),
    )
    op.create_index(
        "ix_operational_improvement_status_updated",
        "operational_improvement_candidate",
        ["status", "updated_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_operational_improvement_status_updated", table_name="operational_improvement_candidate"
    )
    op.drop_table("operational_improvement_candidate")
    op.drop_index("ix_operational_alert_status_seen", table_name="operational_alert")
    op.drop_table("operational_alert")
    op.drop_index("ix_operational_metric_dimension_time", table_name="operational_metric_point")
    op.drop_table("operational_metric_point")
