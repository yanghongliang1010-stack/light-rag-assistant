"""仅供桌面浏览器回归：新建临时合成库，运行实际 API 和导入 Worker。"""

from __future__ import annotations

import logging
import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))


def main() -> None:
    from scripts.run_public_tests import public_test_environment

    browser_test_port = int(os.environ.get("QA_CORE_BROWSER_TEST_PORT", "8874"))
    registration_test = os.environ.get("QA_CORE_BROWSER_TEST_REGISTRATION", "false") == "true"
    if not 1024 <= browser_test_port <= 65535:
        raise SystemExit("QA_CORE_BROWSER_TEST_PORT must be between 1024 and 65535")

    # Sanitize before importing any application module; never load local .env.
    clean = public_test_environment(os.environ)
    clean.update(
        QA_CORE_MOCK_SYSTEM_ENABLED="true",
        QA_CORE_MULTI_AGENT_ENABLED="true",
        QA_CORE_AGENT_RUNTIME="supervisor",
        QA_CORE_CREATIVE_DEMO_ENABLED="true",
    )
    os.environ.clear()
    os.environ.update(clean)
    if registration_test:
        # 仅显式隔离验收使用本机测试信箱，不启动SMTP、不发送邮件。
        os.environ.update(
            QA_CORE_PUBLIC_REGISTRATION_ENABLED="true",
            QA_CORE_REGISTRATION_CODE_SECRET="public-synthetic-registration-secret-2026",
            QA_CORE_SMTP_HOST="127.0.0.1",
            QA_CORE_SMTP_USERNAME="synthetic",
            QA_CORE_SMTP_PASSWORD="synthetic-unused",
            QA_CORE_SMTP_SENDER="synthetic@example.invalid",
        )
    os.chdir(BACKEND_ROOT)
    logging.disable(logging.CRITICAL)

    import uvicorn
    from alembic import command
    from alembic.config import Config
    from app import main as runtime
    from app.agent_runtime import runtime_from_environment
    from app.auth_bootstrap import create_initial_admin
    from app.auth_service import AuthenticationService
    from app.feedback_store import SqlFeedbackStore
    from app.import_admission import ImportAdmissionService, PrivateImportStorage
    from app.import_models import agent_definition, workflow_definition
    from app.ingestion_worker import IngestionWorker
    from app.knowledge_store import KnowledgeBasePublisher
    from app.multi_agent_recorder import SqlMultiAgentRunRecorder
    from app.multi_agent_store import MultiAgentDefinitionStore
    from app.operational_observability import SqlOperationalObservabilityStore
    from app.release_governance import ReleaseGovernanceStore
    from sqlalchemy import create_engine

    with tempfile.TemporaryDirectory(prefix="qa-core-browser-synthetic-") as directory:
        root = Path(directory)
        database_url = f"sqlite:///{root / 'synthetic.sqlite3'}"
        config = Config(str(BACKEND_ROOT.parent / "alembic.ini"))
        config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
        config.set_main_option("sqlalchemy.url", database_url)
        command.upgrade(config, "head")
        engine = create_engine(database_url, connect_args={"check_same_thread": False})
        with engine.begin() as connection:
            create_initial_admin(
                connection, login_name="synthetic.owner", password="Synthetic-Only-2026!"
            )
        runtime.auth_service = AuthenticationService(engine)
        if registration_test:
            import app.auth_registration as registration
            from fastapi import HTTPException

            mailbox = {}

            def capture_email(settings, email, code):
                mailbox[email] = code

            registration._send_email = capture_email

            @runtime.app.get("/__synthetic_registration_code", include_in_schema=False)
            def synthetic_code(email: str):
                if email not in mailbox:
                    raise HTTPException(404)
                return {"code": mailbox[email]}

        # 仅隔离合成环境明确播种示例目录；正式目录不会自动回退 JSON。
        from app.auth_bootstrap import app_user
        from app.catalog_csv import DEFAULT_CATALOG_SOURCE
        from app.catalog_service import CatalogService
        from sqlalchemy import select

        with engine.connect() as connection:
            owner_id = connection.execute(select(app_user.c.user_id)).scalar_one()
        catalogue = CatalogService(engine)
        for item in runtime.commerce_store.legacy.list_products():
            catalogue.save(
                {
                    "product_id": item.product_id,
                    "source_system": DEFAULT_CATALOG_SOURCE,
                    "name": item.name,
                    "price": item.price,
                    "status": item.status,
                    "description": item.description,
                    "category_name": "演示商品",
                },
                owner_id,
            )
        from app.catalog_models import catalog_entry

        with engine.begin() as connection:
            connection.execute(catalog_entry.update().values(origin="demo"))
        # 原验收只播种商品，SQL目录的库存为未知；通过实际Worker发布公开库存夹具。
        # 不把库存直接补成零，不改变正式服务的数据来源。
        import hashlib
        from datetime import date
        from uuid import uuid4

        from app.import_admission import ImportSubmission, StagedImportFile
        from app.import_connectors import MANUAL_INVENTORY_SCHEMA_VERSION

        class SeedDispatcher:
            def dispatch(self, task_id):
                pass

        inventory = "snapshot_at,product_id,available_stock,locked_stock,in_transit_stock\n"
        for item in runtime.commerce_store.legacy.list_products():
            inventory += f"2026-01-15T12:00:00+08:00,{item.product_id},{item.stock},0,0\n"
        payload = inventory.encode()
        relative = f"incoming/{uuid4()}.csv"
        (root / "incoming").mkdir(exist_ok=True)
        (root / relative).write_bytes(payload)
        seed = ImportAdmissionService(engine, SeedDispatcher()).admit(
            submitted_by_user_id=owner_id,
            submission=ImportSubmission(
                source_system="manual_inventory_csv",
                batch_type="DAILY_PARTITION_SNAPSHOT",
                source_export_id="public-synthetic-baseline",
                schema_version=MANUAL_INVENTORY_SCHEMA_VERSION,
                authorization_scope_ref="public-synthetic",
                business_date_start=date(2026, 1, 15),
                business_date_end=date(2026, 1, 15),
                complete_snapshot=True,
            ),
            staged_files=[
                StagedImportFile(
                    "INVENTORY_SNAPSHOT",
                    hashlib.sha256(payload).hexdigest(),
                    relative,
                    len(payload),
                )
            ],
        )
        assert IngestionWorker(engine, root).run(seed.task_id).state == "completed"
        runtime.knowledge_publisher = KnowledgeBasePublisher(engine)
        runtime.feedback_store = SqlFeedbackStore(engine)
        runtime.operational_observability_store = SqlOperationalObservabilityStore(engine)
        runtime.multi_agent_definition_store = MultiAgentDefinitionStore(engine)
        runtime.multi_agent_definition_store.ensure_seeded()
        # Register only the bundled synthetic baseline, leaving UI-created drafts governed.
        with engine.begin() as connection:
            for table in (agent_definition, workflow_definition):
                connection.execute(
                    table.update()
                    .where(table.c.version == "v1", table.c.state == "draft")
                    .values(state="registered", row_version=table.c.row_version + 1)
                )
        runtime.multi_agent_control_plane = runtime.multi_agent_definition_store.control_plane()
        runtime.multi_agent_run_recorder = SqlMultiAgentRunRecorder(
            engine, control_plane=runtime.multi_agent_control_plane
        )
        runtime.release_governance_store = ReleaseGovernanceStore(engine)
        runtime._reload_engines()
        runtime.agent_runtime = runtime_from_environment(
            runtime.assistant,
            multi_agent_engine=runtime.multi_agent_engine,
            supervisor_engine=runtime.multi_agent_supervisor_engine,
            run_recorder=runtime.multi_agent_run_recorder,
        )

        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="synthetic-ingestion") as pool:

            class Dispatcher:
                def dispatch(self, task_id: str) -> None:
                    pool.submit(IngestionWorker(engine, root).run, task_id)

            runtime.import_admission = (
                ImportAdmissionService(engine, Dispatcher()),
                PrivateImportStorage(root),
            )
            try:
                uvicorn.run(
                    runtime.app,
                    host="127.0.0.1",
                    port=browser_test_port,
                    log_level="critical",
                    access_log=False,
                )
            finally:
                pool.shutdown(wait=True)
                engine.dispose()


if __name__ == "__main__":
    main()
