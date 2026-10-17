"""外部连接与只读同步；复用商品预检、文件接收、Worker 和原子发布。"""

import io
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import inspect, or_, select, update
from starlette.datastructures import UploadFile

from app.catalog_csv import PRODUCT_CATALOG_SCHEMA, CatalogError
from app.catalog_service import CatalogService
from app.external_models import external_connection_state as runtime
from app.external_models import external_sync_record as records
from app.external_providers import DEMO_CONNECTOR, DEMO_CONNECTOR_KEY, demo_enabled, provider_for
from app.import_admission import ImportSubmission
from app.import_connector_drafts import ImportConnectorDraftInput, ImportConnectorDraftService
from app.import_connectors import import_capabilities
from app.import_models import import_connector_draft as drafts
from app.import_models import import_task


def utc(value):
    return value.replace(tzinfo=UTC) if value and value.tzinfo is None else value


class ExternalConnections:
    def __init__(self, admission, storage):
        self.admission, self.storage, self.engine = admission, storage, admission.engine
        if not inspect(self.engine).has_table("external_sync_record"):
            raise CatalogError("外部接入数据库尚未升级，请完成 0040 迁移。", 503)

    @staticmethod
    def capabilities():
        connectors = import_capabilities()["connectors"]
        for row in connectors:
            row["sync_modes"] = [
                mode for mode in row["sync_modes"] if mode["key"] != "manual_export_csv"
            ]
            row["transport"] = "只读 API 接入 · 需要平台授权与适配器"
            row["supported_upload_profiles"] = ["product_catalog"]
        if demo_enabled():
            connectors.insert(0, dict(DEMO_CONNECTOR))
        return {
            "connectors": connectors,
            "datasets": [{"key": "product_catalog", "display_name": "商品资料"}],
        }

    def _owned(self, connection, identifier, actor):
        row = (
            connection.execute(
                select(drafts).where(
                    drafts.c.connector_draft_id == identifier, drafts.c.created_by_user_id == actor
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise CatalogError("未找到当前账号的连接配置。", 404)
        return row

    def create(self, payload, actor):
        if payload["sync_mode"] == "manual_export_csv":
            raise CatalogError("外部接入只支持 API/事件接口。手动文件请在商品页上传。")
        if payload["upload_profile_key"] != "product_catalog":
            raise CatalogError("当前外部同步目标为商品资料。")
        if payload["connector_key"] == DEMO_CONNECTOR_KEY and not demo_enabled():
            raise CatalogError("当前环境未开放演示连接。", 503)
        created = ImportConnectorDraftService(self.engine).create(
            user_id=actor, draft=ImportConnectorDraftInput(**payload)
        )
        with self.engine.begin() as c:
            c.execute(
                runtime.insert().values(
                    connection_id=created.connector_draft_id, state="configured", row_version=1
                )
            )
        return next(
            row for row in self.list(actor) if row["connection_id"] == created.connector_draft_id
        )

    def list(self, actor):
        with self.engine.begin() as c:
            rows = list(
                c.execute(
                    select(
                        drafts,
                        runtime.c.state,
                        runtime.c.row_version,
                        runtime.c.tested_at,
                        runtime.c.last_task_id,
                        runtime.c.last_success_at,
                        runtime.c.last_error,
                    )
                    .select_from(drafts)
                    # 原草稿目录使用 outerjoin；API 接入只列出已登记运行状态的连接。
                    # .outerjoin(runtime, runtime.c.connection_id == drafts.c.connector_draft_id)
                    .join(runtime, runtime.c.connection_id == drafts.c.connector_draft_id)
                    .where(drafts.c.created_by_user_id == actor)
                    .order_by(drafts.c.updated_at.desc())
                ).mappings()
            )
            output = []
            for row in rows:
                state = row["state"] or "configured"
                task = None
                if row["last_task_id"]:
                    task = (
                        c.execute(
                            select(import_task).where(import_task.c.task_id == row["last_task_id"])
                        )
                        .mappings()
                        .one_or_none()
                    )
                    # 原先每次读取都用旧任务覆盖状态；只归并本次正在同步的任务。
                    # if task and task["state"] in ("completed", "failed"):
                    if state == "syncing" and task and task["state"] in ("completed", "failed"):
                        state = "connected" if task["state"] == "completed" else "error"
                        values = {
                            "state": state,
                            "last_error": None
                            if state == "connected"
                            else "同步任务未发布，请查看同步记录。",
                        }
                        if state == "connected":
                            values["last_success_at"] = task["finished_at"]
                        c.execute(
                            update(runtime)
                            .where(runtime.c.connection_id == row["connector_draft_id"])
                            .values(**values)
                        )
                output.append(
                    {
                        "connection_id": row["connector_draft_id"],
                        "connector_key": row["connector_key"],
                        "connection_name": row["connection_name"],
                        "resource_reference": row["resource_reference"],
                        "sync_mode": row["sync_mode"],
                        "schedule_key": row["schedule_key"],
                        "state": state,
                        "row_version": row["row_version"] or 0,
                        "tested_at": utc(row["tested_at"]),
                        "last_success_at": utc(task["finished_at"])
                        if task and task["state"] == "completed"
                        else utc(row["last_success_at"]),
                        "last_task_id": row["last_task_id"],
                        "task_state": task["state"] if task else None,
                        "error": values["last_error"]
                        if row["state"] == "syncing"
                        and task
                        and task["state"] in ("completed", "failed")
                        else row["last_error"],
                        "mode": "demo" if row["connector_key"] == DEMO_CONNECTOR_KEY else "real",
                        "source_system": "external__" + UUID(row["connector_draft_id"]).hex,
                    }
                )
            return output

    def test(self, identifier, actor):
        with self.engine.connect() as c:
            row = self._owned(c, identifier, actor)
        try:
            payload, version = provider_for(row["connector_key"]).read(row["resource_reference"])
            from app.catalog_csv import parse_catalog_csv

            items, _, _, _ = parse_catalog_csv(payload)
        except CatalogError as error:
            with self.engine.begin() as c:
                if c.execute(
                    select(runtime.c.connection_id).where(runtime.c.connection_id == identifier)
                ).scalar_one_or_none():
                    c.execute(
                        update(runtime)
                        .where(runtime.c.connection_id == identifier)
                        .values(state="error", last_error=str(error), tested_at=None)
                    )
            raise
        with self.engine.begin() as c:
            prior = (
                c.execute(select(runtime).where(runtime.c.connection_id == identifier))
                .mappings()
                .one_or_none()
            )
            if prior and prior["state"] == "syncing":
                raise CatalogError("同步正在处理，请等待结果。", 409)
            values = {
                "state": "connected",
                "tested_at": datetime.now(UTC),
                "last_error": None,
                "row_version": (prior["row_version"] + 1) if prior else 1,
            }
            if prior:
                c.execute(
                    update(runtime).where(runtime.c.connection_id == identifier).values(**values)
                )
            else:
                c.execute(runtime.insert().values(connection_id=identifier, **values))
        return {
            "connected": True,
            "mode": "demo" if row["connector_key"] == DEMO_CONNECTOR_KEY else "real",
            "remote_version": version,
            "product_count": len(items),
        }

    def set_demo_version(self, identifier, actor, version):
        if version not in ("catalog-v1", "catalog-v2"):
            raise CatalogError("请选择已登记演示版本。")
        with self.engine.begin() as c:
            row = self._owned(c, identifier, actor)
            if row["connector_key"] != DEMO_CONNECTOR_KEY or not demo_enabled():
                raise CatalogError("真实平台不能切换演示版本。", 403)
            status = c.execute(
                select(runtime.c.state).where(runtime.c.connection_id == identifier)
            ).scalar_one_or_none()
            if status == "syncing":
                raise CatalogError("同步尚未完成。", 409)
            c.execute(
                update(drafts)
                .where(drafts.c.connector_draft_id == identifier)
                .values(resource_reference=version, updated_at=datetime.now(UTC))
            )
            c.execute(
                update(runtime)
                .where(runtime.c.connection_id == identifier)
                .values(state="configured", tested_at=None, row_version=runtime.c.row_version + 1)
            )
        return {"resource_reference": version}

    async def sync(self, identifier, actor):
        now = datetime.now(UTC)
        token = str(uuid4())
        sync_id = str(uuid4())
        staged = []
        admitted = None
        self.list(actor)  # Reconcile completed tasks before claiming a new attempt.
        with self.engine.begin() as c:
            row = self._owned(c, identifier, actor)
            status = (
                c.execute(select(runtime).where(runtime.c.connection_id == identifier))
                .mappings()
                .one_or_none()
            )
            if status is None or status["tested_at"] is None:
                raise CatalogError("请先完成连接测试。", 409)
            if status["last_task_id"]:
                task_state = c.execute(
                    select(import_task.c.state).where(
                        import_task.c.task_id == status["last_task_id"]
                    )
                ).scalar_one_or_none()
                if task_state not in ("completed", "failed"):
                    raise CatalogError("已有同步任务正在处理，请查看进度。", 409)
            claimed = c.execute(
                update(runtime)
                .where(
                    runtime.c.connection_id == identifier,
                    or_(runtime.c.lease_until.is_(None), runtime.c.lease_until < now),
                )
                .values(
                    state="syncing",
                    lease_token=token,
                    lease_until=now + timedelta(minutes=5),
                    row_version=runtime.c.row_version + 1,
                )
            )
            if claimed.rowcount != 1:
                raise CatalogError("连接正在同步，请稍后查看。", 409)
            c.execute(
                records.insert().values(
                    sync_id=sync_id,
                    connection_id=identifier,
                    state="preparing",
                    summary={},
                    started_at=now,
                )
            )
        try:
            payload, version = provider_for(row["connector_key"]).read(row["resource_reference"])
            source = "external__" + UUID(identifier).hex
            preview = CatalogService(self.engine).preview(payload, source, actor)
            if not preview["valid"]:
                raise CatalogError("外部资料未通过完整校验；商品目录未更新。")
            staged = [
                await self.storage.stage(
                    UploadFile(io.BytesIO(payload), filename="external-products.csv"),
                    entity_kind="PRODUCT_MASTER",
                )
            ]
            result = self.admission.admit(
                submitted_by_user_id=actor,
                submission=ImportSubmission(
                    source_system=source,
                    source_export_id=preview["source_export_id"],
                    schema_version=PRODUCT_CATALOG_SCHEMA,
                    authorization_scope_ref=row["authorization_scope_ref"],
                    catalog_preview_id=preview["preview_id"],
                ),
                staged_files=staged,
            )
            admitted = result
            if result.reused:
                self.storage.remove(staged)
            self._save_admission(
                identifier, token, sync_id, result.task_id, version, preview["counts"]
            )
            return {
                "sync_id": sync_id,
                **result.__dict__,
                "mode": "demo" if row["connector_key"] == DEMO_CONNECTOR_KEY else "real",
            }
        except Exception as error:
            # 原先无条件清理暂存文件；接收事务提交后，文件已归 Worker 所有。
            # self.storage.remove(staged)
            if admitted is None:
                self.storage.remove(staged)
            message = (
                str(error)
                if isinstance(error, CatalogError)
                else "同步准备失败，请检查连接后重试。"
            )
            if admitted is not None:
                message = "同步任务已提交，连接状态保存失败；请到任务中心查看。"
            with self.engine.begin() as c:
                c.execute(
                    update(runtime)
                    .where(runtime.c.connection_id == identifier, runtime.c.lease_token == token)
                    .values(
                        state="syncing" if admitted else "error",
                        last_task_id=admitted.task_id if admitted else status["last_task_id"],
                        last_error=message,
                        lease_token=None,
                        lease_until=None,
                    )
                )
                c.execute(
                    update(records)
                    .where(records.c.sync_id == sync_id)
                    .values(
                        state="submitted" if admitted else "failed",
                        task_id=admitted.task_id if admitted else None,
                        error=message,
                    )
                )
            if isinstance(error, CatalogError):
                raise
            raise CatalogError(message, 503) from error

    def _save_admission(self, identifier, token, sync_id, task_id, version, counts):
        with self.engine.begin() as c:
            c.execute(
                update(runtime)
                .where(runtime.c.connection_id == identifier, runtime.c.lease_token == token)
                .values(last_task_id=task_id, last_error=None, lease_token=None, lease_until=None)
            )
            c.execute(
                update(records)
                .where(records.c.sync_id == sync_id)
                .values(task_id=task_id, state="submitted", remote_version=version, summary=counts)
            )

    def history(self, identifier, actor):
        with self.engine.connect() as c:
            self._owned(c, identifier, actor)
            query = (
                select(records, import_task.c.state.label("task_state"), import_task.c.batch_id)
                .select_from(records)
                .outerjoin(import_task, records.c.task_id == import_task.c.task_id)
                .where(records.c.connection_id == identifier)
                .order_by(records.c.started_at.desc())
                .limit(20)
            )
            return [dict(row) for row in c.execute(query).mappings()]
