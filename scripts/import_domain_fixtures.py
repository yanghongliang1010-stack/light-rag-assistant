"""把公开合成域夹具（财务/CRM/退款）经完整导入链写入 Pilot 数据库。

用法：
    QA_CORE_ENV=pilot .venv/bin/python -m scripts.import_domain_fixtures [--publish-workflows]

流程：PrivateImportStorage 暂存夹具 CSV -> ImportAdmissionService 受理
（内部 task_id）-> IngestionWorker 同步执行 -> 发布为各来源系统当前版本。
夹具全部为 data/examples/ 下的公开合成数据，含自声明元数据；脚本只输出
批次/任务编号与状态，不输出任何业务行。--publish-workflows 为显式管理动作，
把六条新域工作流从 draft 提升为 registered（保留发布门禁）。
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

from starlette.datastructures import UploadFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.auth_bootstrap import app_user  # noqa: E402
from app.import_admission import (  # noqa: E402
    ImportAdmissionService,
    ImportSubmission,
    PrivateImportStorage,
)
from app.ingestion_worker import IngestionWorker  # noqa: E402
from app.multi_agent_store import MultiAgentDefinitionStore  # noqa: E402
from app.runtime_reliability import create_runtime_engine  # noqa: E402
from app.settings import load_dotenv  # noqa: E402

DOMAIN_FIXTURES = (
    {
        "entity_kind": "EXPENSE_DETAIL",
        "source_system": "public-synthetic-finance",
        "scope": "qa-core-domain-example-v1",
        "csv": "qa_core_finance_expenses_public_synthetic.csv",
        "export_id": "public-synthetic-finance-2026-01-v1",
        "start": "2026-01-14",
        "end": "2026-01-16",
    },
    {
        "entity_kind": "LEAD_DETAIL",
        "source_system": "public-synthetic-crm",
        "scope": "qa-core-domain-example-v1",
        "csv": "qa_core_crm_leads_public_synthetic.csv",
        "export_id": "public-synthetic-crm-2026-01-v1",
        "start": "2026-01-14",
        "end": "2026-01-16",
    },
    {
        "entity_kind": "REFUND_DETAIL",
        "source_system": "public-synthetic-refund",
        "scope": "qa-core-domain-example-v1",
        "csv": "qa_core_refunds_public_synthetic.csv",
        "export_id": "public-synthetic-refund-2026-01-v1",
        "start": "2026-01-14",
        "end": "2026-01-16",
    },
)

WORKFLOW_KEYS_TO_PUBLISH = (
    "finance-metric",
    "finance-expense-query",
    "crm-metric",
    "crm-lead-query",
    "refund-progress-query",
    "trend-evidence",
)


class NoopDispatcher:
    """Pilot 脚本同步执行，不投递 Celery 队列。"""

    def dispatch(self, task_id: str) -> None:
        del task_id


async def _stage_csv(storage: PrivateImportStorage, fixture: dict) -> object:
    from app.import_admission import StagedImportFile

    path = ROOT / "data/examples" / fixture["csv"]
    upload = UploadFile(file=path.open("rb"), filename=path.name)
    staged = await storage.stage(upload, entity_kind=fixture["entity_kind"])
    return StagedImportFile(
        entity_kind=staged.entity_kind,
        file_sha256=staged.file_sha256,
        storage_key=staged.storage_key,
        byte_size=staged.byte_size,
    )


def _import_domain_fixture(engine, private_root: Path, fixture: dict, user_id: str) -> None:
    storage = PrivateImportStorage(private_root)
    staged = asyncio.run(_stage_csv(storage, fixture))
    admission = ImportAdmissionService(engine, NoopDispatcher())
    submission = ImportSubmission(
        source_system=fixture["source_system"],
        source_export_id=fixture["export_id"],
        schema_version="qa-core-public-example-v1",
        authorization_scope_ref=fixture["scope"],
        batch_type="HISTORICAL_FULL",
        time_basis="business_date",
        timezone="Asia/Shanghai",
        currency="CNY",
        session_mode="NO_SESSION",
        business_date_start=date.fromisoformat(fixture["start"]),
        business_date_end=date.fromisoformat(fixture["end"]),
        complete_snapshot=True,
    )
    admitted = admission.admit(
        submitted_by_user_id=user_id,
        submission=submission,
        staged_files=[staged],
        correlation_id=str(uuid4()),
        now=datetime.now(UTC),
    )
    result = IngestionWorker(engine, private_root).run(admitted.task_id)
    print(
        f"[{fixture['entity_kind']}] batch={admitted.batch_id} task={admitted.task_id} "
        f"state={result.state} candidate={result.candidate_data_version_id or '-'}"
    )
    if result.state != "completed":
        raise SystemExit(f"导入失败：{fixture['entity_kind']} state={result.state}")


def _publish_domain_workflows(engine) -> None:
    store = MultiAgentDefinitionStore(engine)
    store.ensure_seeded()
    for workflow_key in WORKFLOW_KEYS_TO_PUBLISH:
        try:
            version = store.publish_workflow(workflow_key=workflow_key)
            print(f"[workflow] {workflow_key} published -> {version}")
        except Exception as error:  # WORKFLOW_NOT_FOUND / WORKFLOW_ALREADY_REGISTERED
            print(f"[workflow] {workflow_key} skipped: {error}")


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="导入公开合成域夹具到 Pilot")
    parser.add_argument(
        "--publish-workflows",
        action="store_true",
        help="把六条新域工作流从 draft 发布为 registered",
    )
    args = parser.parse_args()
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    private_root_value = os.getenv("QA_CORE_PRIVATE_ROOT", "").strip()
    private_root = Path(private_root_value)
    if not database_url or not private_root_value or private_root == Path("."):
        raise SystemExit("需要 QA_CORE_DATABASE_URL 与 QA_CORE_PRIVATE_ROOT")
    engine = create_runtime_engine(database_url)
    try:
        with engine.connect() as connection:
            user_id = connection.execute(
                app_user.select().where(app_user.c.account_state == "active").limit(1)
            ).scalar_one_or_none()
        if user_id is None:
            raise SystemExit("数据库中没有可用操作员账号")
        for fixture in DOMAIN_FIXTURES:
            _import_domain_fixture(engine, private_root, fixture, str(user_id))
        if args.publish_workflows:
            _publish_domain_workflows(engine)
    finally:
        engine.dispose()
    print("域夹具导入完成（无业务内容输出，详情以版本记录为准）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
