# =============================================================================
# QA Core 模块说明：backend/tests/test_feedback_store.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""阶段 15 反馈分类、处理状态和安全引用的公开合成回归。"""

from __future__ import annotations

import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from app.auth_bootstrap import metadata
from app.execution_records import question_execution
from app.feedback_store import (
    FeedbackStoreError,
    InMemoryFeedbackStore,
    SqlFeedbackStore,
    store_from_environment,
)
from app.import_models import agent_run, assistant_feedback
from sqlalchemy import create_engine, select


class FeedbackStoreTests(unittest.TestCase):
    def _submit(self, store):
        return store.submit(
            session_id="web-synthetic-session",
            feedback_kind="needs_improvement",
            category="routing",
            created_by_username="owner.admin",
        )

    def test_in_memory_feedback_keeps_only_safe_classification_and_state(self) -> None:
        store = InMemoryFeedbackStore()
        created = self._submit(store)
        self.assertEqual(created.status, "open")
        self.assertEqual(store.persistence, "mock_ephemeral")

        updated = store.update_status(
            feedback_id=created.feedback_id,
            status="resolved",
            actor_username="owner.admin",
            expected_row_version=created.row_version,
            resolution_code="EVAL_CASE_ADDED",
        )
        self.assertEqual(updated.status, "resolved")
        self.assertEqual(updated.assigned_to_username, "owner.admin")
        with self.assertRaisesRegex(FeedbackStoreError, "FEEDBACK_OPTIMISTIC_CONFLICT"):
            store.update_status(
                feedback_id=created.feedback_id,
                status="dismissed",
                actor_username="owner.admin",
                expected_row_version=created.row_version,
            )

    def test_feedback_rejects_uncontrolled_text_field_and_invalid_categories(self) -> None:
        store = InMemoryFeedbackStore()
        with self.assertRaisesRegex(FeedbackStoreError, "FEEDBACK_FIELD_FORBIDDEN"):
            store.submit(
                session_id="web-synthetic-session",
                feedback_kind="helpful",
                category="other",
                created_by_username="owner.admin",
                comment="raw user text is intentionally not part of this contract",
            )
        with self.assertRaisesRegex(FeedbackStoreError, "FEEDBACK_CATEGORY_INVALID"):
            store.submit(
                session_id="web-synthetic-session",
                feedback_kind="helpful",
                category="free_text",
                created_by_username="owner.admin",
            )

    def test_sql_store_persists_feedback_with_valid_execution_and_run_references(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            engine = create_engine(f"sqlite:///{Path(directory) / 'feedback.sqlite3'}")
            metadata.create_all(engine)
            store = SqlFeedbackStore(engine)
            now = datetime.now(UTC)
            agent_run_id = str(uuid4())
            execution_id = str(uuid4())
            with engine.begin() as connection:
                connection.execute(
                    agent_run.insert().values(
                        run_id=agent_run_id,
                        correlation_id="feedback-store-test",
                        workflow_key="retail-operations-supervisor",
                        workflow_version="1.0.0",
                        route_intent="product_query",
                        execution_mode="fixed_graph",
                        answer_mode="local_tool",
                        reason_code=None,
                        run_state="success",
                        total_elapsed_ms=10,
                        model_called=False,
                        prompt_tokens=None,
                        completion_tokens=None,
                        parent_run_id=None,
                        release_ref=None,
                        policy_ref="policy-test-v1",
                        skill_revisions=[],
                        tool_elapsed_ms=4,
                        retry_count=0,
                        model_latency_ms=None,
                        token_status="unknown",
                        cost_status="unknown",
                        degraded_path=None,
                        runtime_ref="qa-core-native-v1",
                        created_at=now,
                    )
                )
                connection.execute(
                    question_execution.insert().values(
                        execution_id=execution_id,
                        correlation_id=None,
                        route_decision="product_query",
                        outcome_code="local_tool_success",
                        reason_code=None,
                        data_version_id=None,
                        knowledge_base_version_id=None,
                        metric_contract_version=None,
                        prompt_contract_version=None,
                        retrieval_contract_version=None,
                        model_runtime_ref=None,
                        model_runtime_mode="NO_MODEL_POLICY",
                        answer_mode="local_tool",
                        started_at=now,
                        finished_at=now,
                        latency_ms=0,
                    )
                )
            created = store.submit(
                session_id="web-synthetic-session",
                feedback_kind="needs_improvement",
                category="routing",
                created_by_username="owner.admin",
                agent_run_id=agent_run_id,
                execution_id=execution_id,
            )
            self.assertEqual(created.status, "open")
            self.assertEqual(len(store.list()), 1)
            self.assertEqual(created.agent_run_id, agent_run_id)
            self.assertEqual(created.execution_id, execution_id)
            with engine.connect() as connection:
                stored = (
                    connection.execute(
                        select(assistant_feedback).where(
                            assistant_feedback.c.feedback_id == created.feedback_id
                        )
                    )
                    .mappings()
                    .one()
                )
            self.assertEqual(str(stored["agent_run_id"]), agent_run_id)
            self.assertEqual(str(stored["execution_id"]), execution_id)
            with self.assertRaisesRegex(FeedbackStoreError, "FEEDBACK_AGENT_RUN_NOT_FOUND"):
                store.submit(
                    session_id="web-synthetic-session",
                    feedback_kind="helpful",
                    category="other",
                    created_by_username="owner.admin",
                    agent_run_id="00000000-0000-0000-0000-000000000001",
                )
            with self.assertRaisesRegex(FeedbackStoreError, "FEEDBACK_EXECUTION_NOT_FOUND"):
                store.submit(
                    session_id="web-synthetic-session",
                    feedback_kind="helpful",
                    category="other",
                    created_by_username="owner.admin",
                    execution_id="00000000-0000-0000-0000-000000000002",
                )
            engine.dispose()

    def test_environment_store_does_not_label_sqlite_as_postgresql_persistence(self) -> None:
        with patch.dict("os.environ", {"QA_CORE_DATABASE_URL": "sqlite:///:memory:"}, clear=False):
            with self.assertRaisesRegex(RuntimeError, "必须是 PostgreSQL"):
                store_from_environment()


if __name__ == "__main__":
    unittest.main()
