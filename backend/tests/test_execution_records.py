# =============================================================================
# QA Core 模块说明：backend/tests/test_execution_records.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from app import import_models  # noqa: F401
from app.auth_bootstrap import metadata
from app.execution_records import (
    ExecutionVersionRecord,
    SqlExecutionRecorder,
    question_execution,
    recorder_from_environment,
)
from app.observability import correlation_context
from sqlalchemy import create_engine, select


class ExecutionRecordTests(unittest.TestCase):
    def test_testing_mode_disables_execution_recorder(self) -> None:
        environment = {
            "QA_CORE_TESTING": "true",
            "QA_CORE_EXECUTION_RECORDING_ENABLED": "true",
            "QA_CORE_DATABASE_URL": "postgresql+psycopg://qa_core_owner@127.0.0.1:55432/qa_core_pilot",
        }
        with patch.dict("os.environ", environment, clear=True):
            self.assertIsNone(recorder_from_environment())

    def test_persists_versions_without_question_answer_or_document_text(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            engine = create_engine(f"sqlite:///{Path(directory) / 'execution.sqlite3'}")
            metadata.create_all(engine)
            record = ExecutionVersionRecord(
                route_decision="mixed_analysis",
                outcome_code="mixed_model_organized",
                reason_code=None,
                data_version_id=None,
                knowledge_base_version_id="00000000-0000-4000-8000-000000000020",
                metric_contract_version="metric-dataco-v0.3",
                prompt_contract_version="prompt-mixed-organizer-v1",
                retrieval_contract_version="retrieval-local-v1",
                model_runtime_ref="public-synthetic-model",
                model_runtime_mode="LOCAL_MODEL_APPROVED",
                answer_mode="mixed_model_organized",
                started_at=datetime(2026, 8, 24, tzinfo=UTC),
                finished_at=datetime(2026, 8, 24, 0, 0, 1, tzinfo=UTC),
                latency_ms=1_000,
            )

            correlation_id = "00000000-0000-4000-8000-000000000802"
            with correlation_context(correlation_id):
                execution_id = SqlExecutionRecorder(engine).record(record)

            with engine.connect() as connection:
                stored = (
                    connection.execute(
                        select(question_execution).where(
                            question_execution.c.execution_id == execution_id
                        )
                    )
                    .mappings()
                    .one()
                )
            self.assertEqual(stored["prompt_contract_version"], "prompt-mixed-organizer-v1")
            self.assertEqual(stored["model_runtime_ref"], "public-synthetic-model")
            self.assertEqual(stored["knowledge_base_version_id"], record.knowledge_base_version_id)
            self.assertEqual(stored["correlation_id"], correlation_id)
            self.assertNotIn("question", question_execution.c)
            self.assertNotIn("answer", question_execution.c)
            self.assertNotIn("document_text", question_execution.c)


if __name__ == "__main__":
    unittest.main()
