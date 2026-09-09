"""在临时公开合成环境运行多 Agent 评测集并写出安全基线。

评测集与执行环境全部公开合成（临时 SQLite：已发布指标版本 + 授权知识库 +
registered 三条工作流），不读取 .env、私有数据或现有 Pilot。结果 JSON 只包含
聚合指标，不包含问题、答案或业务值。
"""

from __future__ import annotations

import tempfile
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine

from app import import_models  # noqa: F401
from app.agent_eval import (
    EVAL_CASES,
    aggregate,
    assert_eval_cases,
    evaluate_case,
    write_baseline,
)
from app.auth_bootstrap import metadata
from app.import_models import data_version, import_batch, order_detail_fact, product
from app.knowledge_store import (
    DatabaseAuthorizedRagService,
    KnowledgeBasePublisher,
    KnowledgeDocumentInput,
)
from app.memory import ConversationMemory
from app.multi_agent_control_plane import (
    DefinitionState,
    LocalMultiAgentControlPlane,
    WorkflowDefinition,
    build_default_control_plane,
)
from app.multi_agent_engine import FixedGraphExecutionEngine
from app.structured_metrics import ControlledMetricQueryService

SOURCE_SYSTEM = "public-synthetic"
NOW = datetime(2026, 9, 9, tzinfo=UTC)
TODAY = date(2026, 1, 14)
TOMORROW = date(2026, 1, 15)


def _registered(plane: LocalMultiAgentControlPlane, key: str) -> WorkflowDefinition:
    workflow = next(w for w in plane.list_workflows() if w.workflow_key == key)
    return WorkflowDefinition(
        workflow_key=workflow.workflow_key,
        display_name=workflow.display_name,
        description=workflow.description,
        version=workflow.version,
        state=DefinitionState.REGISTERED,
        route_intents=workflow.route_intents,
        steps=workflow.steps,
        execution_mode=workflow.execution_mode,
    )


def main() -> int:
    assert_eval_cases()
    with tempfile.TemporaryDirectory(prefix="qa-core-agent-eval-") as directory:
        engine_uri = f"sqlite:///{Path(directory) / 'eval.sqlite3'}"
        engine = create_engine(engine_uri)
        metadata.create_all(engine)
        now = NOW
        batch_id = str(uuid4())
        version_id = str(uuid4())
        product_key = str(uuid4())
        with engine.begin() as connection:
            connection.execute(
                import_batch.insert().values(
                    batch_id=batch_id,
                    submitted_by_user_id="00000000-0000-4000-8000-000000000099",
                    batch_type="HISTORICAL_FULL",
                    source_system=SOURCE_SYSTEM,
                    source_export_id="synthetic-eval-v1",
                    schema_version="qa-core-public-example-v1",
                    idempotency_key="synthetic-eval-key-v1",
                    received_at=now,
                    time_basis="business_date",
                    timezone="UTC",
                    currency=None,
                    session_mode="NO_SESSION",
                    business_date_start=TODAY,
                    business_date_end=TOMORROW,
                    complete_snapshot=True,
                    authorization_scope_ref="public-synthetic-eval-v1",
                    created_at=now,
                    updated_at=now,
                )
            )
            connection.execute(
                data_version.insert().values(
                    data_version_id=version_id,
                    version_key="version-eval-v1",
                    origin_batch_id=batch_id,
                    schema_version="qa-core-public-example-v1",
                    source_system=SOURCE_SYSTEM,
                    session_mode="NO_SESSION",
                    data_date_start=TODAY,
                    data_date_end=TOMORROW,
                    source_exported_at=None,
                    received_at=now,
                    visibility_state="published",
                    published_at=now,
                    retired_at=None,
                    rejection_reason_code=None,
                    created_at=now,
                )
            )
            connection.execute(
                product.insert().values(
                    product_key=product_key,
                    source_system=SOURCE_SYSTEM,
                    source_product_id="SYN-P001",
                    created_at=now,
                    retired_at=None,
                )
            )
            facts = [
                (
                    version_id,
                    product_key,
                    "SYN-L001",
                    TODAY,
                    2,
                    "110.00",
                    True,
                    "55.00",
                ),
                (
                    version_id,
                    product_key,
                    "SYN-L002",
                    TODAY,
                    1,
                    "80.00",
                    True,
                    "31.00",
                ),
                (
                    version_id,
                    product_key,
                    "SYN-L003",
                    TOMORROW,
                    3,
                    "90.00",
                    True,
                    "45.00",
                ),
                (
                    version_id,
                    product_key,
                    "SYN-L004",
                    TOMORROW,
                    1,
                    "45.00",
                    False,
                    "22.25",
                ),
            ]
            for index, fact in enumerate(facts, start=1):
                connection.execute(
                    order_detail_fact.insert().values(
                        order_detail_fact_id=str(uuid4()),
                        data_version_id=fact[0],
                        source_order_detail_id=fact[2],
                        source_order_id=f"SYN-O{index:03d}",
                        product_key=fact[1],
                        ordered_at_local=datetime(2026, 1, fact[3].day, 10, 0, 0),
                        business_date=fact[3],
                        order_status="已完成" if fact[6] else "已取消",
                        is_formal_sales_status=fact[6],
                        item_quantity=fact[4],
                        original_unit_price=Decimal(fact[5]),
                        gross_sales_amount=Decimal(fact[5]),
                        discount_amount=Decimal("0"),
                        recorded_sales_amount=Decimal(fact[5]),
                        recorded_profit_amount=Decimal(fact[7]),
                        created_at=now,
                    )
                )
        publisher = KnowledgeBasePublisher(engine)
        publisher.publish(
            version_key="kb-eval-v1",
            documents=(
                KnowledgeDocumentInput(
                    source_name="after-sales-policy-synthetic-v1",
                    document_kind="POLICY",
                    text="公开合成售后政策：商品签收后七天内可以申请无理由退货。",
                    authorization_scope_ref="public-synthetic-eval-v1",
                ),
                KnowledgeDocumentInput(
                    source_name="ops-sop-synthetic-v1",
                    document_kind="SOP",
                    text="运营复盘流程：先核对销售额与订单明细，再整理问题清单。",
                    authorization_scope_ref="public-synthetic-eval-v1",
                ),
            ),
            now=now,
        )
        plane = build_default_control_plane()
        plane = LocalMultiAgentControlPlane(
            agents=plane.list_agents(),
            workflows=tuple(
                _registered(plane, key)
                for key in ("structured-evidence", "knowledge-evidence", "mixed-evidence")
            ),
        )
        engine_obj = FixedGraphExecutionEngine(
            control_plane=plane,
            structured_metrics=ControlledMetricQueryService(engine, source_system=SOURCE_SYSTEM),
            authorized_rag=DatabaseAuthorizedRagService(engine),
            memory=ConversationMemory(),
        )
        results: list[dict] = []
        for case in EVAL_CASES:
            import time

            started = time.monotonic()
            try:
                outcome = engine_obj.run(session_id="eval-session", question=case.question)
                item = evaluate_case(outcome, case)
                item["steps"] = [
                    {"step_key": s.step_key, "status": s.status} for s in outcome.trace.steps
                ]
            except Exception as error:
                item = {"question_ok": False, "reason": str(error), "steps": []}
            item["expected_shape"] = case.expected_shape
            item["elapsed_ms"] = round((time.monotonic() - started) * 1000)
            results.append(item)
        baseline = aggregate(results, model_called=False)
        path = write_baseline(baseline)
    print(
        f"评测完成：{baseline['case_count']} 题，路由准确率 "
        f"{baseline['route_accuracy']:.2%}，基线写入 {path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
