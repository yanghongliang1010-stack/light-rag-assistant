# =============================================================================
# QA Core 模块说明：backend/app/import_admission.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""导入文件的安全接收、批次登记和提交后任务投递。"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid4

from celery import Celery
from fastapi import UploadFile
from sqlalchemy import or_, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app.import_models import import_batch, import_file, import_task, import_task_checkpoint
from app.ingestion_checkpoints import (
    CHECKPOINT_HANDLER_VERSION,
    MANIFEST_LOCKED,
    checkpoint_summary,
)
from app.observability import normalize_correlation_id
from app.runtime_reliability import configure_celery_reliability, create_runtime_engine
from app.settings import load_dotenv

# Worker 与预检目前只支持 UTF-8 CSV。拒绝 xlsx 比"接收后必然失败"更安全、可理解。
ALLOWED_IMPORT_SUFFIXES = {".csv"}
ALLOWED_ENTITY_KINDS = {
    "ORDER_DETAIL",
    "PRODUCT_MASTER",
    "INVENTORY_SNAPSHOT",
    # 阶段 14：多业务域实体
    "EXPENSE_DETAIL",
    "LEAD_DETAIL",
    "REFUND_DETAIL",
}
MAX_IMPORT_FILES = 10
MAX_IMPORT_FILE_BYTES = 100 * 1024 * 1024
UPLOAD_CHUNK_BYTES = 1024 * 1024
INGEST_TASK_NAME = "qa_core.ingest_and_publish"
INGEST_QUEUE_NAME = "qa_core.ingestion"
DISPATCH_LEASE = timedelta(minutes=1)


class ImportAdmissionError(ValueError):
    """导入接收层只暴露不含私有内容的受控错误码。"""


class TaskDispatcher(Protocol):
    """任务投递器只能接收内部 task_id。"""

    def dispatch(self, task_id: str) -> None: ...


@dataclass(frozen=True)
class ImportSubmission:
    source_system: str
    source_export_id: str
    schema_version: str
    authorization_scope_ref: str
    batch_type: str = "HISTORICAL_FULL"
    time_basis: str = "SOURCE_LOCAL_UNKNOWN"
    timezone: str | None = None
    currency: str | None = None
    session_mode: str = "NO_SESSION"
    business_date_start: date | None = None
    business_date_end: date | None = None
    complete_snapshot: bool = True
    catalog_preview_id: str | None = None


@dataclass(frozen=True)
class StagedImportFile:
    entity_kind: str
    file_sha256: str
    storage_key: str
    byte_size: int


@dataclass(frozen=True)
class ImportAdmissionResult:
    batch_id: str
    task_id: str
    state: str
    dispatch_state: str
    reused: bool = False


class PrivateImportStorage:
    """只在受控私有根目录写入生成文件名，绝不保留客户端路径。"""

    def __init__(self, private_root: Path) -> None:
        self.private_root = private_root.resolve()
        self.incoming_root = self.private_root / "incoming"

    async def stage(self, upload: UploadFile, *, entity_kind: str) -> StagedImportFile:
        _validate_entity_kind(entity_kind)
        suffix = _validated_suffix(upload.filename or "")
        self.incoming_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        storage_key = f"incoming/{uuid4()}{suffix}"
        destination = self.private_root / storage_key
        digest = hashlib.sha256()
        byte_size = 0
        try:
            with destination.open("xb") as handle:
                os.chmod(destination, 0o600)
                while chunk := await upload.read(UPLOAD_CHUNK_BYTES):
                    byte_size += len(chunk)
                    if byte_size > MAX_IMPORT_FILE_BYTES:
                        raise ImportAdmissionError("UPLOAD_SIZE_REJECTED")
                    digest.update(chunk)
                    handle.write(chunk)
        except Exception:
            if destination.exists():
                destination.unlink()
            raise
        return StagedImportFile(
            entity_kind=entity_kind,
            file_sha256=digest.hexdigest(),
            storage_key=storage_key,
            byte_size=byte_size,
        )

    def remove(self, staged_files: list[StagedImportFile]) -> None:
        """仅删除本次生成且尚未登记成功的文件。"""
        for staged_file in staged_files:
            candidate = (self.private_root / staged_file.storage_key).resolve()
            if candidate.parent == self.incoming_root and candidate.exists():
                candidate.unlink()


class CeleryTaskDispatcher:
    """提交后仅向专用队列发送 task_id。"""

    def __init__(self, redis_url: str) -> None:
        self.celery = Celery("qa_core", broker=redis_url)
        self.celery.conf.update(
            task_default_queue=INGEST_QUEUE_NAME,
            task_routes={INGEST_TASK_NAME: {"queue": INGEST_QUEUE_NAME}},
            worker_prefetch_multiplier=1,
            task_ignore_result=True,
        )
        configure_celery_reliability(self.celery)

    def dispatch(self, task_id: str) -> None:
        canonical_task_id = str(UUID(task_id))
        self.celery.send_task(
            INGEST_TASK_NAME,
            args=[canonical_task_id],
            kwargs={},
            queue=INGEST_QUEUE_NAME,
        )


class ImportAdmissionService:
    """先提交 PostgreSQL 事实，再触发异步投递；不执行导入业务。"""

    def __init__(self, engine: Engine, dispatcher: TaskDispatcher) -> None:
        self.engine = engine
        self.dispatcher = dispatcher

    def admit(
        self,
        *,
        submitted_by_user_id: str,
        submission: ImportSubmission,
        staged_files: list[StagedImportFile],
        correlation_id: str | None = None,
        now: datetime | None = None,
    ) -> ImportAdmissionResult:
        _validate_submission(submission, staged_files)
        received_at = now or datetime.now(UTC)
        batch_id = str(uuid4())
        task_id = str(uuid4())
        correlation_id = normalize_correlation_id(correlation_id)
        manifest_fingerprint = _manifest_fingerprint(submission, staged_files)
        idempotency_key = _idempotency_key(submission, manifest_fingerprint)
        try:
            with self.engine.begin() as connection:
                existing = self._existing_result(connection, idempotency_key)
                if existing is not None:
                    return existing
                connection.execute(
                    import_batch.insert().values(
                        batch_id=batch_id,
                        submitted_by_user_id=submitted_by_user_id,
                        batch_type=submission.batch_type,
                        source_system=submission.source_system,
                        source_export_id=submission.source_export_id,
                        schema_version=submission.schema_version,
                        idempotency_key=idempotency_key,
                        source_exported_at=None,
                        received_at=received_at,
                        time_basis=submission.time_basis,
                        timezone=submission.timezone,
                        currency=submission.currency,
                        session_mode=submission.session_mode,
                        business_date_start=submission.business_date_start,
                        business_date_end=submission.business_date_end,
                        complete_snapshot=submission.complete_snapshot,
                        previous_cursor=None,
                        current_cursor=None,
                        authorization_scope_ref=submission.authorization_scope_ref,
                        created_at=received_at,
                        updated_at=received_at,
                    )
                )
                connection.execute(
                    import_file.insert(),
                    [
                        {
                            "import_file_id": str(uuid4()),
                            "batch_id": batch_id,
                            "entity_kind": item.entity_kind,
                            "file_sha256": item.file_sha256,
                            "storage_key": item.storage_key,
                            "storage_state": "incoming",
                            "quarantined_at": None,
                            "byte_size": item.byte_size,
                            "created_at": received_at,
                        }
                        for item in staged_files
                    ],
                )
                connection.execute(
                    import_task.insert().values(
                        task_id=task_id,
                        correlation_id=correlation_id,
                        batch_id=batch_id,
                        attempt_no=1,
                        recovered_from_task_id=None,
                        manifest_fingerprint=manifest_fingerprint,
                        task_type="INGEST_AND_PUBLISH",
                        state="pending",
                        created_at=received_at,
                        state_changed_at=received_at,
                        claimed_at=None,
                        claim_token=None,
                        claim_expires_at=None,
                        dispatch_state="pending",
                        dispatch_attempts=0,
                        last_dispatch_at=None,
                        dispatched_at=None,
                        finished_at=None,
                        failed_from_state=None,
                        failure_code=None,
                        created_by_user_id=submitted_by_user_id,
                    )
                )
                # 商品预览和任务在同一事务内登记，Worker 不会抢先读取未绑定的计划。
                from app.catalog_service import register_import_plan

                register_import_plan(
                    connection,
                    batch_id,
                    submission,
                    staged_files,
                    submitted_by_user_id,
                    received_at,
                )
                connection.execute(
                    import_task_checkpoint.insert().values(
                        checkpoint_id=str(uuid4()),
                        task_id=task_id,
                        checkpoint_key=MANIFEST_LOCKED[1],
                        sequence_no=MANIFEST_LOCKED[0],
                        input_fingerprint=manifest_fingerprint,
                        handler_version=CHECKPOINT_HANDLER_VERSION,
                        summary_json=checkpoint_summary(
                            file_count=len(staged_files),
                            total_byte_count=sum(item.byte_size for item in staged_files),
                        ),
                        completed_at=received_at,
                    )
                )
        except IntegrityError:
            with self.engine.connect() as connection:
                existing = self._existing_result(connection, idempotency_key)
            if existing is not None:
                return existing
            raise
        dispatch_state = self.dispatch_pending_task(task_id, now=received_at)
        return ImportAdmissionResult(
            batch_id=batch_id,
            task_id=task_id,
            state="pending",
            dispatch_state=dispatch_state,
        )

    def dispatch_pending_task(self, task_id: str, *, now: datetime | None = None) -> str:
        """以短租约领取一条 Outbox 记录；发送失败后保留 pending 供扫描器重试。"""
        canonical_task_id = str(UUID(task_id))
        current_time = now or datetime.now(UTC)
        stale_before = current_time - DISPATCH_LEASE
        with self.engine.begin() as connection:
            claimed = connection.execute(
                update(import_task)
                .where(
                    import_task.c.task_id == canonical_task_id,
                    import_task.c.state == "pending",
                    or_(
                        import_task.c.dispatch_state == "pending",
                        (
                            (import_task.c.dispatch_state == "dispatching")
                            & or_(
                                import_task.c.last_dispatch_at.is_(None),
                                import_task.c.last_dispatch_at < stale_before,
                            )
                        ),
                    ),
                )
                .values(
                    dispatch_state="dispatching",
                    dispatch_attempts=import_task.c.dispatch_attempts + 1,
                    last_dispatch_at=current_time,
                )
            )
            if claimed.rowcount != 1:
                state = connection.execute(
                    select(import_task.c.dispatch_state).where(
                        import_task.c.task_id == canonical_task_id
                    )
                ).scalar_one_or_none()
                return "queued" if state == "queued" else "pending_dispatch"
        try:
            self.dispatcher.dispatch(canonical_task_id)
        except Exception:
            with self.engine.begin() as connection:
                connection.execute(
                    update(import_task)
                    .where(
                        import_task.c.task_id == canonical_task_id,
                        import_task.c.dispatch_state == "dispatching",
                    )
                    .values(dispatch_state="pending")
                )
            return "pending_dispatch"
        with self.engine.begin() as connection:
            connection.execute(
                update(import_task)
                .where(
                    import_task.c.task_id == canonical_task_id,
                    import_task.c.dispatch_state == "dispatching",
                )
                .values(dispatch_state="queued", dispatched_at=current_time)
            )
        return "queued"

    def dispatch_pending(self, *, limit: int = 50, now: datetime | None = None) -> int:
        """扫描持久化 Outbox；可由 Celery Beat 重复执行。"""
        current_time = now or datetime.now(UTC)
        stale_before = current_time - DISPATCH_LEASE
        with self.engine.connect() as connection:
            task_ids = list(
                connection.execute(
                    select(import_task.c.task_id)
                    .where(
                        import_task.c.state == "pending",
                        or_(
                            import_task.c.dispatch_state == "pending",
                            (
                                (import_task.c.dispatch_state == "dispatching")
                                & or_(
                                    import_task.c.last_dispatch_at.is_(None),
                                    import_task.c.last_dispatch_at < stale_before,
                                )
                            ),
                        ),
                    )
                    .order_by(import_task.c.created_at)
                    .limit(max(1, min(limit, 200)))
                ).scalars()
            )
        return sum(
            self.dispatch_pending_task(str(task_id), now=current_time) == "queued"
            for task_id in task_ids
        )

    @staticmethod
    def _existing_result(connection, idempotency_key: str) -> ImportAdmissionResult | None:
        existing = (
            connection.execute(
                select(
                    import_batch.c.batch_id,
                    import_task.c.task_id,
                    import_task.c.state,
                    import_task.c.dispatch_state,
                )
                .join(import_task, import_task.c.batch_id == import_batch.c.batch_id)
                .where(import_batch.c.idempotency_key == idempotency_key)
                .order_by(import_task.c.attempt_no.desc())
            )
            .mappings()
            .first()
        )
        if existing is None:
            return None
        return ImportAdmissionResult(
            batch_id=str(existing["batch_id"]),
            task_id=str(existing["task_id"]),
            state=str(existing["state"]),
            dispatch_state="already_accepted",
            reused=True,
        )


def service_from_environment() -> tuple[ImportAdmissionService, PrivateImportStorage] | None:
    """只在完整 Pilot 导入配置存在时开放真实文件接收入口。"""
    load_dotenv()
    if os.getenv("QA_CORE_TESTING", "false").lower() == "true":
        return None
    if os.getenv("QA_CORE_ENV", "").strip().lower() != "pilot":
        return None
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    private_root = os.getenv("QA_CORE_PRIVATE_ROOT", "").strip()
    redis_url = os.getenv("QA_CORE_REDIS_URL", "").strip()
    enabled = os.getenv("QA_CORE_ENABLE_WORKER", "false").strip().lower() == "true"
    if not database_url or not private_root or not redis_url or not enabled:
        return None
    return (
        ImportAdmissionService(
            create_runtime_engine(database_url), CeleryTaskDispatcher(redis_url)
        ),
        PrivateImportStorage(Path(private_root)),
    )


def dispatch_service_from_environment() -> ImportAdmissionService | None:
    """为 Worker/Beat 构建只处理任务元数据的 Outbox 投递服务。"""
    load_dotenv()
    if os.getenv("QA_CORE_TESTING", "false").lower() == "true":
        return None
    if os.getenv("QA_CORE_ENV", "").strip().lower() != "pilot":
        return None
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    redis_url = os.getenv("QA_CORE_REDIS_URL", "").strip()
    enabled = os.getenv("QA_CORE_ENABLE_WORKER", "false").strip().lower() == "true"
    if not database_url or not redis_url or not enabled:
        return None
    return ImportAdmissionService(
        create_runtime_engine(database_url), CeleryTaskDispatcher(redis_url)
    )


def _validated_suffix(filename: str) -> str:
    if not filename or filename.startswith(".") or any(char in filename for char in "/\\"):
        raise ImportAdmissionError("UPLOAD_NAME_REJECTED")
    if any(ord(char) < 32 for char in filename):
        raise ImportAdmissionError("UPLOAD_NAME_REJECTED")
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_IMPORT_SUFFIXES:
        raise ImportAdmissionError("UPLOAD_TYPE_REJECTED")
    return suffix


def _validate_entity_kind(entity_kind: str) -> None:
    if entity_kind not in ALLOWED_ENTITY_KINDS:
        raise ImportAdmissionError("UPLOAD_ENTITY_KIND_REJECTED")


def _validate_submission(
    submission: ImportSubmission, staged_files: list[StagedImportFile]
) -> None:
    if not 1 <= len(staged_files) <= MAX_IMPORT_FILES:
        raise ImportAdmissionError("UPLOAD_FILE_COUNT_REJECTED")
    if submission.batch_type not in {"HISTORICAL_FULL", "DAILY_PARTITION_SNAPSHOT"}:
        raise ImportAdmissionError("BATCH_TYPE_NOT_ALLOWED")
    if submission.session_mode != "NO_SESSION":
        raise ImportAdmissionError("SESSION_MODE_NOT_ALLOWED")
    if submission.source_system.startswith("catalog__"):
        raise ImportAdmissionError("IMPORT_METADATA_REJECTED")
    for value in (
        submission.source_system,
        submission.source_export_id,
        submission.schema_version,
        submission.authorization_scope_ref,
    ):
        if not value.strip() or len(value) > 128:
            raise ImportAdmissionError("IMPORT_METADATA_REJECTED")
    if submission.business_date_start and submission.business_date_end:
        if submission.business_date_end < submission.business_date_start:
            raise ImportAdmissionError("IMPORT_DATE_RANGE_REJECTED")
    if submission.batch_type == "DAILY_PARTITION_SNAPSHOT":
        if (
            not submission.complete_snapshot
            or submission.business_date_start is None
            or submission.business_date_end is None
            or submission.business_date_start != submission.business_date_end
        ):
            raise ImportAdmissionError("DAILY_SNAPSHOT_METADATA_REJECTED")


def _manifest_fingerprint(
    submission: ImportSubmission, staged_files: list[StagedImportFile]
) -> str:
    fields = [
        submission.batch_type,
        submission.source_system,
        submission.source_export_id,
        submission.schema_version,
        submission.authorization_scope_ref,
        submission.session_mode,
    ]
    files = sorted(
        (item.entity_kind, item.file_sha256, str(item.byte_size)) for item in staged_files
    )
    payload = "\x1f".join(fields + ["\x1e".join(item) for item in files])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _idempotency_key(submission: ImportSubmission, manifest_fingerprint: str) -> str:
    """同一清单且同一业务日期范围才复用已有批次。"""
    date_start = (
        submission.business_date_start.isoformat() if submission.business_date_start else ""
    )
    date_end = submission.business_date_end.isoformat() if submission.business_date_end else ""
    payload = "\x1f".join((manifest_fingerprint, date_start, date_end))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
