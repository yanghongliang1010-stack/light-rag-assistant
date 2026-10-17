# =============================================================================
# QA Core 模块说明：backend/app/ingestion_worker.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""受控导入 Worker：只处理已登记的 task_id 与私有 CSV 引用。"""

from __future__ import annotations

import csv
import hashlib
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import UUID, uuid4

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import Table, func, or_, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.catalog_csv import PRODUCT_CATALOG_SCHEMA, CatalogError, worker_product_rows
from app.catalog_service import catalog_version_source
from app.import_connectors import (
    MANUAL_INVENTORY_SCHEMA_VERSION,
    MANUAL_RETAIL_SCHEMA_VERSION,
)
from app.import_models import (
    data_version,
    expense_detail_fact,
    import_batch,
    import_failure_report,
    import_file,
    import_task,
    import_task_checkpoint,
    inventory_snapshot_fact,
    lead_pipeline_fact,
    order_detail_fact,
    product,
    product_snapshot,
    refund_detail_fact,
)
from app.import_publication import ImportPublicationService, PublicationError
from app.ingestion_checkpoints import (
    CANDIDATE_VERSION_ALLOCATED,
    CHECKPOINT_HANDLER_VERSION,
    EXPENSE_FACTS_STAGED,
    INDEX_REQUIREMENT_DECIDED,
    INDEX_VERIFIED_OR_NA,
    INPUTS_VERIFIED,
    INVENTORY_FACTS_STAGED,
    LEAD_FACTS_STAGED,
    MANIFEST_LOCKED,
    ORDER_FACTS_STAGED,
    PRODUCT_SNAPSHOT_STAGED,
    RECONCILIATION_PASSED,
    REFUND_FACTS_STAGED,
    SCHEMA_AND_KEYS_VALIDATED,
    checkpoint_summary,
)
from app.observability import correlation_context, log_event, new_correlation_id
from app.settings import load_dotenv

PUBLIC_SYNTHETIC_SCHEMA_VERSION = "qa-core-public-example-v1"
DATACO_PROCESSED_SCHEMA_VERSION = "dataco-v1-processed"
FORMAL_SALES_STATUSES = {"已完成", "已关闭"}
# 阶段 14：多业务域单实体批次的表头、正式状态与批次组成。
RETAIL_KIND_SET = frozenset({"PRODUCT_MASTER", "ORDER_DETAIL"})
INVENTORY_KIND_SET = frozenset({"INVENTORY_SNAPSHOT"})
INVENTORY_HEADERS = {
    "snapshot_at",
    "product_id",
    "available_stock",
    "locked_stock",
    "in_transit_stock",
}
EXPENSE_HEADERS = {
    "expense_id",
    "expense_category",
    "department_name",
    "expense_status",
    "applied_at",
    "recorded_expense_amount",
}
LEAD_HEADERS = {
    "lead_id",
    "lead_stage",
    "source_channel",
    "owner_region",
    "status",
    "created_at",
    "pipeline_amount",
}
REFUND_HEADERS = {
    "refund_id",
    "order_id",
    "refund_status",
    "refund_reason_code",
    "applied_at",
    "refund_amount",
}
FORMAL_EXPENSE_STATUSES = {"已报销", "已入账"}
FORMAL_LEAD_STATUSES = {"跟进中", "已确认"}
FORMAL_REFUND_STATUSES = {"退款完成", "已关闭"}
WORKER_CLAIM_LEASE = timedelta(minutes=30)
_DOMAIN_KIND_SETS = frozenset(
    frozenset({kind}) for kind in ("EXPENSE_DETAIL", "LEAD_DETAIL", "REFUND_DETAIL")
)
PRODUCT_HEADERS = {
    "product_id",
    "product_name",
    "category_name",
    "listed_price",
    "product_status",
    "department_name",
}
ORDER_HEADERS = {
    "order_detail_id",
    "order_id",
    "ordered_at",
    "product_id",
    "item_quantity",
    "original_unit_price",
    "gross_sales_amount",
    "discount_amount",
    "recorded_sales_amount",
    "recorded_profit_amount",
    "order_status",
}
DATACO_PRODUCT_HEADERS = {
    "商品编号",
    "商品名称(中文)",
    "商品分类",
    "商品售价",
    "商品状态",
    "所属部门",
}
DATACO_ORDER_HEADERS = {
    "支付方式",
    "实际发货天数",
    "计划配送天数",
    "单笔订单利润",
    "客户累计消费额",
    "配送状态",
    "延迟发货风险",
    "分类ID",
    "商品分类",
    "客户城市",
    "客户国家",
    "客户ID",
    "客户类型",
    "客户州/省",
    "部门ID",
    "部门名称",
    "市场区域",
    "收货城市",
    "收货国家",
    "订单客户ID",
    "下单时间",
    "订单ID",
    "商品条码ID",
    "明细折扣额",
    "明细折扣率",
    "订单明细ID",
    "商品单价(原价)",
    "明细利润率",
    "购买数量",
    "销售额",
    "明细总额",
    "订单利润",
    "收货大区",
    "收货州/省",
    "订单状态",
    "商品编号",
    "商品分类ID",
    "商品描述",
    "商品图片链接",
    "商品名称(原文)",
    "商品售价",
    "商品状态",
    "发货时间",
    "配送方式",
    "商品名称(中文)",
}
FORBIDDEN_FIELD_NAMES = {
    "name",
    "full_name",
    "phone",
    "mobile",
    "address",
    "id_card",
    "payment_account",
    "order_note",
}
MAX_IMPORT_ATTEMPTS = 3
TRANSIENT_FAILURE_CODES = {
    "DEPENDENCY_TEMPORARILY_UNAVAILABLE",
    "PRIVATE_STORAGE_TEMPORARILY_UNAVAILABLE",
    "WORKER_TIME_LIMIT_EXCEEDED",
}

_FAILURE_REPORTS = {
    "CATALOG_CONFLICT_REQUIRES_PREVIEW": (
        "catalog_conflict",
        "商品目录在预览后已更新，或导入与人工编辑冲突；本批次未发布。",
        "在商品页重新校验并确认文件，不要直接重试旧批次。",
    ),
    "SENSITIVE_FIELD_REJECTED": (
        "data_privacy",
        "文件包含不允许导入的个人或敏感字段。",
        "删除这些字段后，以新的导出文件重新提交。",
    ),
    "INPUT_FINGERPRINT_MISMATCH": (
        "input_integrity",
        "导入文件与提交时登记的内容不一致，无法继续处理。",
        "重新取得完整文件后，重新提交新的导入批次。",
    ),
    "TASK_INPUTS_MISSING": (
        "input_integrity",
        "导入所需文件不完整，无法继续处理。",
        "补齐完整文件后，重新提交新的导入批次。",
    ),
    "INPUT_STORAGE_REFERENCE_REJECTED": (
        "input_integrity",
        "导入文件引用不符合安全要求，无法继续处理。",
        "从受控来源重新提交文件，不要复用当前批次。",
    ),
    "CSV_ENCODING_REJECTED": (
        "data_format",
        "文件编码不符合当前导入格式要求。",
        "按 UTF-8 CSV 格式重新导出后再提交。",
    ),
    "CSV_HEADER_MISSING": (
        "data_format",
        "文件缺少必需的表头，无法识别字段。",
        "使用当前模板重新导出完整文件后再提交。",
    ),
    "CSV_SCHEMA_MISMATCH": (
        "data_format",
        "文件字段与当前导入模板不一致。",
        "核对模板和字段版本后，重新导出并提交。",
    ),
    "CSV_PARSE_INVALID": (
        "data_format",
        "文件格式无法正确解析。",
        "重新导出完整 CSV 文件后再提交。",
    ),
    "EMPTY_REQUIRED_FILE": (
        "data_quality",
        "必需文件没有可用数据，无法建立完整批次。",
        "确认来源导出范围后，重新提交完整文件。",
    ),
    "DUPLICATE_PRODUCT_ID": (
        "data_quality",
        "商品编号存在重复，无法确定唯一商品记录。",
        "在来源文件中修正重复商品编号后重新提交。",
    ),
    "DUPLICATE_ORDER_DETAIL_ID": (
        "data_quality",
        "订单明细编号存在重复，无法避免重复累计。",
        "在来源文件中修正重复明细后重新提交。",
    ),
    "UNKNOWN_PRODUCT_ID": (
        "data_quality",
        "订单明细引用了商品文件中不存在的商品。",
        "补齐商品资料或修正订单商品编号后重新提交。",
    ),
    "ORDER_AMOUNT_RELATION_INVALID": (
        "data_quality",
        "订单金额、数量或折扣之间的关系不符合校验规则。",
        "核对来源金额和数量后重新导出并提交。",
    ),
    "DUPLICATE_EXPENSE_ID": (
        "data_quality",
        "报销单编号存在重复，无法避免重复累计。",
        "在来源文件中修正重复报销单编号后重新提交。",
    ),
    "DUPLICATE_LEAD_ID": (
        "data_quality",
        "线索/商机编号存在重复，无法避免重复累计。",
        "在来源文件中修正重复编号后重新提交。",
    ),
    "DUPLICATE_REFUND_ID": (
        "data_quality",
        "退款单编号存在重复，无法避免重复累计。",
        "在来源文件中修正重复退款单编号后重新提交。",
    ),
    "DUPLICATE_INVENTORY_PRODUCT_ID": (
        "data_quality",
        "同一库存快照中存在重复商品编号，无法确定唯一库存值。",
        "在来源文件中合并或修正重复商品编号后重新提交。",
    ),
    "INVENTORY_STOCK_NEGATIVE": (
        "data_quality",
        "库存数量不能为负数，无法发布该库存快照。",
        "核对可用、锁定和在途库存后重新导出并提交。",
    ),
}
_DATA_FORMAT_FAILURE_CODES = {
    "SCHEMA_VERSION_NOT_SUPPORTED",
    "BATCH_TYPE_NOT_ALLOWED",
    "REQUIRED_FILES_MISSING",
    "REQUIRED_FIELD_MISSING",
    "INTEGER_FIELD_INVALID",
    "MONEY_FIELD_INVALID",
    "DATETIME_FIELD_INVALID",
    "DAILY_SNAPSHOT_DATE_SCOPE_INVALID",
}


class IngestionError(ValueError):
    """Worker 使用的受控失败码，绝不包含输入行或私有路径。"""


class TransientIngestionError(RuntimeError):
    """只允许列入白名单的基础设施问题创建下一次受控尝试。"""

    def __init__(self, failure_code: str) -> None:
        if failure_code not in TRANSIENT_FAILURE_CODES:
            raise ValueError("TRANSIENT_FAILURE_CODE_REJECTED")
        super().__init__(failure_code)


class WorkerClaimLost(RuntimeError):
    """当前执行者的数据库租约已失效；不得再写入任务结果。"""


@dataclass(frozen=True)
class WorkerResult:
    task_id: str
    state: str
    candidate_data_version_id: str | None
    index_result: str
    cache_cleanup_state: str | None = None
    retry_task_id: str | None = None


class IngestionWorker:
    """处理公开合成 CSV 合同，并在全部当前门禁通过后发布版本。"""

    def __init__(
        self,
        engine: Engine,
        private_root: Path,
        *,
        publication_service: ImportPublicationService | None = None,
    ) -> None:
        self.engine = engine
        self.private_root = private_root.resolve()
        self.incoming_root = (self.private_root / "incoming").resolve()
        self.quarantine_root = (self.private_root / "quarantine").resolve()
        self.publication_service = publication_service or ImportPublicationService(engine)

    def run(self, task_id: str, *, now: datetime | None = None) -> WorkerResult:
        task_id = str(UUID(task_id))
        current_time = now or datetime.now(UTC)
        task, claim_token = self._claim(task_id, current_time)
        correlation_id = str(task.get("correlation_id") or new_correlation_id())
        with correlation_context(correlation_id):
            log_event(
                "import.worker_started",
                component="worker",
                task_id=task_id,
                task_state=str(task["state"]),
                outcome="success",
            )
            if claim_token is None:
                return WorkerResult(task_id, str(task["state"]), None, "not_started")
            failure_state = "validating"
            try:
                batch, files = self._load_inputs(task_id)
                self._ensure_manifest_checkpoint(task, files, current_time)
                self._record_checkpoint(
                    task_id,
                    INPUTS_VERIFIED,
                    str(task["manifest_fingerprint"]),
                    checkpoint_summary(
                        file_count=len(files),
                        total_byte_count=sum(int(item["byte_size"]) for item in files),
                    ),
                    current_time,
                )
                validated = self._read_and_validate(batch, files)
                if set(validated) == RETAIL_KIND_SET:
                    summary = checkpoint_summary(
                        product_count=len(validated["PRODUCT_MASTER"]),
                        order_detail_count=len(validated["ORDER_DETAIL"]),
                    )
                elif set(validated) == INVENTORY_KIND_SET:
                    summary = checkpoint_summary(
                        inventory_snapshot_count=len(validated["INVENTORY_SNAPSHOT"])
                    )
                else:
                    summary = checkpoint_summary(
                        domain_record_count=len(next(iter(validated.values())))
                    )
                self._record_checkpoint(
                    task_id,
                    SCHEMA_AND_KEYS_VALIDATED,
                    str(task["manifest_fingerprint"]),
                    summary,
                    current_time,
                )
                failure_state = "processing"
                candidate_id = self._stage_candidate(
                    batch,
                    task_id,
                    claim_token,
                    str(task["manifest_fingerprint"]),
                    validated,
                    current_time,
                )
                self._finish_indexing(
                    task_id, claim_token, str(task["manifest_fingerprint"]), current_time
                )
                publication = self.publication_service.publish(
                    task_id, now=current_time, claim_token=claim_token
                )
            except WorkerClaimLost:
                return WorkerResult(task_id, self._task_state(task_id), None, "claim_lost")
            except IngestionError as error:
                failure_code = str(error)
                if not self._fail(task_id, claim_token, failure_state, failure_code, current_time):
                    return WorkerResult(task_id, self._task_state(task_id), None, "claim_lost")
                self._quarantine_permanent_failure(task_id, failure_code, current_time)
                return WorkerResult(task_id, "failed", None, "not_applicable")
            except PublicationError as error:
                if not self._fail(task_id, claim_token, "indexing", str(error), current_time):
                    return WorkerResult(task_id, self._task_state(task_id), None, "claim_lost")
                return WorkerResult(task_id, "failed", None, "not_applicable")
            except TransientIngestionError as error:
                failure_code = str(error)
                if not self._fail(task_id, claim_token, failure_state, failure_code, current_time):
                    return WorkerResult(task_id, self._task_state(task_id), None, "claim_lost")
                retry_task_id = self._create_recovery_attempt(task_id, failure_code, current_time)
                return WorkerResult(
                    task_id,
                    "failed",
                    None,
                    "not_applicable",
                    retry_task_id=retry_task_id,
                )
            except (ConnectionError, TimeoutError):
                failure_code = "DEPENDENCY_TEMPORARILY_UNAVAILABLE"
                if not self._fail(task_id, claim_token, failure_state, failure_code, current_time):
                    return WorkerResult(task_id, self._task_state(task_id), None, "claim_lost")
                retry_task_id = self._create_recovery_attempt(task_id, failure_code, current_time)
                return WorkerResult(
                    task_id,
                    "failed",
                    None,
                    "not_applicable",
                    retry_task_id=retry_task_id,
                )
            except SoftTimeLimitExceeded:
                failure_code = "WORKER_TIME_LIMIT_EXCEEDED"
                if not self._fail(task_id, claim_token, failure_state, failure_code, current_time):
                    return WorkerResult(task_id, self._task_state(task_id), None, "claim_lost")
                retry_task_id = self._create_recovery_attempt(task_id, failure_code, current_time)
                return WorkerResult(
                    task_id,
                    "failed",
                    None,
                    "not_applicable",
                    retry_task_id=retry_task_id,
                )
            except Exception:
                if not self._fail(
                    task_id,
                    claim_token,
                    failure_state,
                    "UNEXPECTED_INGESTION_FAILURE",
                    current_time,
                ):
                    return WorkerResult(task_id, self._task_state(task_id), None, "claim_lost")
                return WorkerResult(task_id, "failed", None, "not_applicable")
            return WorkerResult(
                task_id,
                "completed",
                candidate_id,
                "not_applicable_no_authorized_documents",
                cache_cleanup_state=publication.cache_cleanup_state,
            )

    def _claim(self, task_id: str, current_time: datetime) -> tuple[dict[str, object], str | None]:
        claim_token = str(uuid4())
        with self.engine.begin() as connection:
            claimed = connection.execute(
                update(import_task)
                .where(
                    import_task.c.task_id == task_id,
                    or_(
                        import_task.c.state == "pending",
                        (
                            import_task.c.state.in_(("validating", "processing", "indexing"))
                            & or_(
                                import_task.c.claim_expires_at.is_(None),
                                import_task.c.claim_expires_at <= current_time,
                            )
                        ),
                    ),
                )
                .values(
                    state="validating",
                    state_changed_at=current_time,
                    claimed_at=current_time,
                    claim_token=claim_token,
                    claim_expires_at=current_time + WORKER_CLAIM_LEASE,
                )
            )
            task = (
                connection.execute(select(import_task).where(import_task.c.task_id == task_id))
                .mappings()
                .one_or_none()
            )
        if task is None:
            raise IngestionError("TASK_NOT_FOUND")
        if claimed.rowcount == 0:
            return dict(task), None
        return {**dict(task), "state": "validating", "claim_token": claim_token}, claim_token

    def _task_state(self, task_id: str) -> str:
        with self.engine.connect() as connection:
            state = connection.execute(
                select(import_task.c.state).where(import_task.c.task_id == task_id)
            ).scalar_one_or_none()
        return str(state or "failed")

    def _ensure_manifest_checkpoint(
        self, task: dict[str, object], files: list[dict[str, object]], current_time: datetime
    ) -> None:
        """兼容旧的已登记任务；新任务在接收事务内已创建该记录。"""
        with self.engine.begin() as connection:
            exists = connection.execute(
                select(import_task_checkpoint.c.checkpoint_id).where(
                    import_task_checkpoint.c.task_id == str(task["task_id"]),
                    import_task_checkpoint.c.checkpoint_key == MANIFEST_LOCKED[1],
                )
            ).scalar_one_or_none()
            if exists is None:
                self._insert_checkpoint(
                    connection,
                    str(task["task_id"]),
                    MANIFEST_LOCKED,
                    str(task["manifest_fingerprint"]),
                    checkpoint_summary(
                        file_count=len(files),
                        total_byte_count=sum(int(item["byte_size"]) for item in files),
                    ),
                    current_time,
                )

    def _load_inputs(self, task_id: str) -> tuple[dict[str, object], list[dict[str, object]]]:
        with self.engine.connect() as connection:
            row = (
                connection.execute(
                    select(import_batch, import_file)
                    .join(import_file, import_file.c.batch_id == import_batch.c.batch_id)
                    .join(import_task, import_task.c.batch_id == import_batch.c.batch_id)
                    .where(import_task.c.task_id == task_id)
                    .order_by(import_file.c.entity_kind)
                )
                .mappings()
                .all()
            )
        if not row:
            raise IngestionError("TASK_INPUTS_MISSING")
        batch = {key: value for key, value in row[0].items() if key in import_batch.c}
        files = [
            {key: value for key, value in item.items() if key in import_file.c} for item in row
        ]
        return batch, files

    def _read_and_validate(
        self, batch: dict[str, object], files: list[dict[str, object]]
    ) -> dict[str, list[dict[str, object]]]:
        """按批次组成读取并校验，返回按 entity_kind 分组后的映射行。"""
        schema_version = str(batch["schema_version"])
        if schema_version not in {
            PUBLIC_SYNTHETIC_SCHEMA_VERSION,
            DATACO_PROCESSED_SCHEMA_VERSION,
            MANUAL_RETAIL_SCHEMA_VERSION,
            MANUAL_INVENTORY_SCHEMA_VERSION,
            PRODUCT_CATALOG_SCHEMA,
        }:
            raise IngestionError("SCHEMA_VERSION_NOT_SUPPORTED")
        by_kind = {str(item["entity_kind"]): item for item in files}
        kind_set = set(by_kind)
        if schema_version == PRODUCT_CATALOG_SCHEMA:
            if kind_set != {"PRODUCT_MASTER"} or batch["batch_type"] != "HISTORICAL_FULL":
                raise IngestionError("REQUIRED_FILES_MISSING")
            file = by_kind["PRODUCT_MASTER"]
            path = (self.private_root / str(file["storage_key"])).resolve()
            if path.parent != self.incoming_root or path.suffix.lower() != ".csv":
                raise IngestionError("INPUT_STORAGE_REFERENCE_REJECTED")
            if not path.is_file() or _sha256(path) != file["file_sha256"]:
                raise IngestionError("INPUT_FINGERPRINT_MISMATCH")
            try:
                return {"PRODUCT_MASTER": worker_product_rows(path.read_bytes())}
            except CatalogError as error:
                raise IngestionError("CSV_SCHEMA_MISMATCH") from error
        if kind_set == RETAIL_KIND_SET:
            return self._read_and_validate_retail(batch, by_kind, schema_version)
        if kind_set == INVENTORY_KIND_SET:
            return self._read_and_validate_inventory(batch, by_kind, schema_version)
        if kind_set in _DOMAIN_KIND_SETS:
            return self._read_and_validate_domain(batch, by_kind)
        raise IngestionError("REQUIRED_FILES_MISSING")

    def _read_and_validate_retail(
        self,
        batch: dict[str, object],
        by_kind: dict[str, dict[str, object]],
        schema_version: str,
    ) -> dict[str, list[dict[str, object]]]:
        if batch["batch_type"] not in {"HISTORICAL_FULL", "DAILY_PARTITION_SNAPSHOT"}:
            raise IngestionError("BATCH_TYPE_NOT_ALLOWED")
        products = self._read_csv(by_kind["PRODUCT_MASTER"])
        orders = self._read_csv(by_kind["ORDER_DETAIL"])
        if not products or not orders:
            raise IngestionError("EMPTY_REQUIRED_FILE")
        if schema_version in {PUBLIC_SYNTHETIC_SCHEMA_VERSION, MANUAL_RETAIL_SCHEMA_VERSION}:
            self._verify_headers(products, PRODUCT_HEADERS)
            self._verify_headers(orders, ORDER_HEADERS)
            mapped_products = [self._map_product(row) for row in products]
            mapped_orders = [self._map_order(row) for row in orders]
        else:
            self._verify_headers(products, DATACO_PRODUCT_HEADERS)
            self._verify_headers(orders, DATACO_ORDER_HEADERS)
            mapped_products = [self._map_dataco_product(row) for row in products]
            mapped_orders = [self._map_dataco_order(row) for row in orders]
        product_ids = [str(item["source_product_id"]) for item in mapped_products]
        if len(product_ids) != len(set(product_ids)):
            raise IngestionError("DUPLICATE_PRODUCT_ID")
        order_detail_ids = [str(item["source_order_detail_id"]) for item in mapped_orders]
        if len(order_detail_ids) != len(set(order_detail_ids)):
            raise IngestionError("DUPLICATE_ORDER_DETAIL_ID")
        if any(str(item["source_product_id"]) not in set(product_ids) for item in mapped_orders):
            raise IngestionError("UNKNOWN_PRODUCT_ID")
        if batch["batch_type"] == "DAILY_PARTITION_SNAPSHOT":
            expected_date = batch["business_date_start"]
            if (
                not batch["complete_snapshot"]
                or expected_date is None
                or batch["business_date_end"] != expected_date
                or any(item["business_date"] != expected_date for item in mapped_orders)
            ):
                raise IngestionError("DAILY_SNAPSHOT_DATE_SCOPE_INVALID")
        return {"PRODUCT_MASTER": mapped_products, "ORDER_DETAIL": mapped_orders}

    def _read_and_validate_inventory(
        self,
        batch: dict[str, object],
        by_kind: dict[str, dict[str, object]],
        schema_version: str,
    ) -> dict[str, list[dict[str, object]]]:
        """库存快照只接受独立的一日完整手动 CSV，不能混入其它实体。"""
        if schema_version != MANUAL_INVENTORY_SCHEMA_VERSION:
            raise IngestionError("SCHEMA_VERSION_NOT_SUPPORTED")
        if batch["batch_type"] != "DAILY_PARTITION_SNAPSHOT":
            raise IngestionError("BATCH_TYPE_NOT_ALLOWED")
        expected_date = batch["business_date_start"]
        if (
            not batch["complete_snapshot"]
            or expected_date is None
            or batch["business_date_end"] != expected_date
        ):
            raise IngestionError("DAILY_SNAPSHOT_DATE_SCOPE_INVALID")
        rows = self._read_csv(by_kind["INVENTORY_SNAPSHOT"])
        if not rows:
            raise IngestionError("EMPTY_REQUIRED_FILE")
        self._verify_headers(rows, INVENTORY_HEADERS)
        mapped = [self._map_inventory_snapshot(row) for row in rows]
        source_product_ids = [str(item["source_product_id"]) for item in mapped]
        if len(source_product_ids) != len(set(source_product_ids)):
            raise IngestionError("DUPLICATE_INVENTORY_PRODUCT_ID")
        if any(item["business_date"] != expected_date for item in mapped):
            raise IngestionError("DAILY_SNAPSHOT_DATE_SCOPE_INVALID")
        return {"INVENTORY_SNAPSHOT": mapped}

    def _read_and_validate_domain(
        self, batch: dict[str, object], by_kind: dict[str, dict[str, object]]
    ) -> dict[str, list[dict[str, object]]]:
        """单实体域批次：仅允许公开合成合同与历史全量批次。"""
        if str(batch["schema_version"]) != PUBLIC_SYNTHETIC_SCHEMA_VERSION:
            raise IngestionError("SCHEMA_VERSION_NOT_SUPPORTED")
        if batch["batch_type"] != "HISTORICAL_FULL":
            raise IngestionError("BATCH_TYPE_NOT_ALLOWED")
        kind = next(iter(by_kind))
        rows = self._read_csv(by_kind[kind])
        if not rows:
            raise IngestionError("EMPTY_REQUIRED_FILE")
        mapper_by_kind = {
            "EXPENSE_DETAIL": (EXPENSE_HEADERS, self._map_expense, "source_expense_id"),
            "LEAD_DETAIL": (LEAD_HEADERS, self._map_lead, "source_lead_id"),
            "REFUND_DETAIL": (REFUND_HEADERS, self._map_refund, "source_refund_id"),
        }
        headers, mapper, source_id_key = mapper_by_kind[kind]
        self._verify_headers(rows, headers)
        mapped = [mapper(row) for row in rows]
        ids = [str(item[source_id_key]) for item in mapped]
        duplicate_code = {
            "EXPENSE_DETAIL": "DUPLICATE_EXPENSE_ID",
            "LEAD_DETAIL": "DUPLICATE_LEAD_ID",
            "REFUND_DETAIL": "DUPLICATE_REFUND_ID",
        }[kind]
        if len(ids) != len(set(ids)):
            raise IngestionError(duplicate_code)
        return {kind: mapped}

    def _read_csv(self, file_record: dict[str, object]) -> list[dict[str, str]]:
        storage_key = str(file_record["storage_key"])
        path = (self.private_root / storage_key).resolve()
        if path.parent != self.incoming_root or path.suffix.lower() != ".csv":
            raise IngestionError("INPUT_STORAGE_REFERENCE_REJECTED")
        try:
            if not path.is_file() or _sha256(path) != file_record["file_sha256"]:
                raise IngestionError("INPUT_FINGERPRINT_MISMATCH")
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle)
                if reader.fieldnames is None:
                    raise IngestionError("CSV_HEADER_MISSING")
                return [dict(row) for row in reader]
        except UnicodeDecodeError as error:
            raise IngestionError("CSV_ENCODING_REJECTED") from error
        except csv.Error as error:
            raise IngestionError("CSV_PARSE_INVALID") from error
        except OSError as error:
            raise TransientIngestionError("PRIVATE_STORAGE_TEMPORARILY_UNAVAILABLE") from error

    @staticmethod
    def _verify_headers(rows: list[dict[str, str]], expected: set[str]) -> None:
        headers = set(rows[0])
        normalized_headers = {header.casefold() for header in headers}
        if normalized_headers & FORBIDDEN_FIELD_NAMES:
            raise IngestionError("SENSITIVE_FIELD_REJECTED")
        if headers != expected:
            raise IngestionError("CSV_SCHEMA_MISMATCH")

    @staticmethod
    def _map_product(row: dict[str, str]) -> dict[str, object]:
        product_id = _required(row, "product_id")
        return {
            "source_product_id": product_id,
            "product_name": _required(row, "product_name"),
            "category_name": _required(row, "category_name"),
            "listed_price": _money(row, "listed_price"),
            "product_status": _required(row, "product_status"),
            "department_name": _required(row, "department_name"),
        }

    @staticmethod
    def _map_order(row: dict[str, str]) -> dict[str, object]:
        quantity = _integer(row, "item_quantity")
        unit_price = _money(row, "original_unit_price")
        gross_sales = _money(row, "gross_sales_amount")
        discount = _money(row, "discount_amount")
        recorded_sales = _money(row, "recorded_sales_amount")
        if (
            quantity <= 0
            or unit_price * quantity != gross_sales
            or gross_sales - discount != recorded_sales
        ):
            raise IngestionError("ORDER_AMOUNT_RELATION_INVALID")
        ordered_at = _local_datetime(row, "ordered_at")
        return {
            "source_order_detail_id": _required(row, "order_detail_id"),
            "source_order_id": _required(row, "order_id"),
            "source_product_id": _required(row, "product_id"),
            "ordered_at_local": ordered_at,
            "business_date": ordered_at.date(),
            "order_status": _required(row, "order_status"),
            "is_formal_sales_status": _required(row, "order_status") in FORMAL_SALES_STATUSES,
            "item_quantity": quantity,
            "original_unit_price": unit_price,
            "gross_sales_amount": gross_sales,
            "discount_amount": discount,
            "recorded_sales_amount": recorded_sales,
            "recorded_profit_amount": _money(row, "recorded_profit_amount", allow_negative=True),
        }

    @staticmethod
    def _map_expense(row: dict[str, str]) -> dict[str, object]:
        status = _required(row, "expense_status")
        applied_at = _local_datetime(row, "applied_at")
        return {
            "source_expense_id": _required(row, "expense_id"),
            "expense_category": _required(row, "expense_category"),
            "department_name": _required(row, "department_name"),
            "expense_status": status,
            "is_formal_expense_status": status in FORMAL_EXPENSE_STATUSES,
            "applied_at_local": applied_at,
            "business_date": applied_at.date(),
            "recorded_expense_amount": _money(row, "recorded_expense_amount"),
        }

    @staticmethod
    def _map_lead(row: dict[str, str]) -> dict[str, object]:
        status = _required(row, "status")
        created_at = _local_datetime(row, "created_at")
        return {
            "source_lead_id": _required(row, "lead_id"),
            "lead_stage": _required(row, "lead_stage"),
            "source_channel": _required(row, "source_channel"),
            "owner_region": _required(row, "owner_region"),
            "lead_status": status,
            "is_formal_lead_status": status in FORMAL_LEAD_STATUSES,
            "created_at_local": created_at,
            "business_date": created_at.date(),
            "pipeline_amount": _money(row, "pipeline_amount", allow_negative=False),
        }

    @staticmethod
    def _map_refund(row: dict[str, str]) -> dict[str, object]:
        applied_at = _local_datetime(row, "applied_at")
        return {
            "source_refund_id": _required(row, "refund_id"),
            "source_order_id": _required(row, "order_id"),
            "refund_status": _required(row, "refund_status"),
            "refund_reason_code": _required(row, "refund_reason_code"),
            "applied_at_local": applied_at,
            "business_date": applied_at.date(),
            "refund_amount": _money(row, "refund_amount", allow_negative=False),
        }

    @staticmethod
    def _map_inventory_snapshot(row: dict[str, str]) -> dict[str, object]:
        snapshot_at = _local_datetime(row, "snapshot_at")
        available_stock = _integer(row, "available_stock")
        locked_stock = _integer(row, "locked_stock")
        in_transit_stock = _integer(row, "in_transit_stock")
        if min(available_stock, locked_stock, in_transit_stock) < 0:
            raise IngestionError("INVENTORY_STOCK_NEGATIVE")
        return {
            "source_product_id": _required(row, "product_id"),
            "snapshot_at_local": snapshot_at,
            "business_date": snapshot_at.date(),
            "available_stock": available_stock,
            "locked_stock": locked_stock,
            "in_transit_stock": in_transit_stock,
        }

    @staticmethod
    def _map_dataco_product(row: dict[str, str]) -> dict[str, object]:
        return {
            "source_product_id": _required(row, "商品编号"),
            "product_name": _required(row, "商品名称(中文)"),
            "category_name": _required(row, "商品分类"),
            "listed_price": _money(row, "商品售价"),
            "product_status": _required(row, "商品状态"),
            "department_name": _required(row, "所属部门"),
        }

    @staticmethod
    def _map_dataco_order(row: dict[str, str]) -> dict[str, object]:
        quantity = _integer(row, "购买数量")
        unit_price = _money(row, "商品单价(原价)")
        gross_sales = _money(row, "销售额")
        discount = _money(row, "明细折扣额")
        recorded_sales = _money(row, "明细总额")
        if (
            quantity <= 0
            or not _money_close(unit_price * quantity, gross_sales)
            or not _money_close(gross_sales - discount, recorded_sales)
        ):
            raise IngestionError("ORDER_AMOUNT_RELATION_INVALID")
        ordered_at = _local_datetime(row, "下单时间")
        status = _required(row, "订单状态")
        return {
            "source_order_detail_id": _required(row, "订单明细ID"),
            "source_order_id": _required(row, "订单ID"),
            "source_product_id": _required(row, "商品编号"),
            "ordered_at_local": ordered_at,
            "business_date": ordered_at.date(),
            "order_status": status,
            "is_formal_sales_status": status in FORMAL_SALES_STATUSES,
            "item_quantity": quantity,
            "original_unit_price": unit_price,
            "gross_sales_amount": gross_sales,
            "discount_amount": discount,
            "recorded_sales_amount": recorded_sales,
            "recorded_profit_amount": _money(row, "订单利润", allow_negative=True),
        }

    def _stage_candidate(
        self,
        batch: dict[str, object],
        task_id: str,
        claim_token: str,
        manifest_fingerprint: str,
        validated: dict[str, list[dict[str, object]]],
        current_time: datetime,
    ) -> str:
        """候选版本落地：零售双实体或单实体受控事实批次各自走固定流水线。"""
        resumed_candidate = self._resume_existing_candidate(
            batch, task_id, claim_token, current_time
        )
        if resumed_candidate is not None:
            return resumed_candidate
        if set(validated) in (RETAIL_KIND_SET, {"PRODUCT_MASTER"}):
            return self._stage_retail_candidate(
                batch,
                task_id,
                claim_token,
                manifest_fingerprint,
                validated["PRODUCT_MASTER"],
                validated.get("ORDER_DETAIL", []),
                current_time,
            )
        return self._stage_domain_candidate(
            batch, task_id, claim_token, manifest_fingerprint, validated, current_time
        )

    def _resume_existing_candidate(
        self,
        batch: dict[str, object],
        task_id: str,
        claim_token: str,
        current_time: datetime,
    ) -> str | None:
        """候选落地事务已完成时复用同一版本，并复制可验证的落地检查点。"""
        batch_id = str(batch["batch_id"])
        with self.engine.begin() as connection:
            candidate_id = connection.execute(
                select(data_version.c.data_version_id).where(
                    data_version.c.origin_batch_id == batch_id,
                    data_version.c.visibility_state == "candidate",
                )
            ).scalar_one_or_none()
            if candidate_id is None:
                return None
            transitioned = connection.execute(
                update(import_task)
                .where(
                    import_task.c.task_id == task_id,
                    import_task.c.state == "validating",
                    import_task.c.claim_token == claim_token,
                )
                .values(state="processing", state_changed_at=current_time)
            )
            if transitioned.rowcount != 1:
                raise WorkerClaimLost()
            checkpoints = (
                connection.execute(
                    select(import_task_checkpoint)
                    .join(import_task, import_task.c.task_id == import_task_checkpoint.c.task_id)
                    .where(
                        import_task.c.batch_id == batch_id,
                        import_task_checkpoint.c.sequence_no.between(40, 70),
                    )
                    .order_by(import_task.c.attempt_no.desc())
                )
                .mappings()
                .all()
            )
            copied_sequences: set[int] = set()
            for checkpoint in checkpoints:
                sequence_no = int(checkpoint["sequence_no"])
                if sequence_no in copied_sequences:
                    continue
                copied_sequences.add(sequence_no)
                self._insert_checkpoint(
                    connection,
                    task_id,
                    (sequence_no, str(checkpoint["checkpoint_key"])),
                    str(checkpoint["input_fingerprint"]),
                    dict(checkpoint["summary_json"]),
                    current_time,
                )
        return str(candidate_id)

    def _stage_domain_candidate(
        self,
        batch: dict[str, object],
        task_id: str,
        claim_token: str,
        manifest_fingerprint: str,
        validated: dict[str, list[dict[str, object]]],
        current_time: datetime,
    ) -> str:
        kind = next(iter(validated))
        rows = validated[kind]
        candidate_id = str(uuid4())
        batch_id = str(batch["batch_id"])
        staged_checkpoint = {
            "EXPENSE_DETAIL": EXPENSE_FACTS_STAGED,
            "LEAD_DETAIL": LEAD_FACTS_STAGED,
            "REFUND_DETAIL": REFUND_FACTS_STAGED,
            "INVENTORY_SNAPSHOT": INVENTORY_FACTS_STAGED,
        }[kind]
        with self.engine.begin() as connection:
            transitioned = connection.execute(
                update(import_task)
                .where(
                    import_task.c.task_id == task_id,
                    import_task.c.state == "validating",
                    import_task.c.claim_token == claim_token,
                )
                .values(state="processing", state_changed_at=current_time)
            )
            if transitioned.rowcount != 1:
                raise WorkerClaimLost()
            connection.execute(
                data_version.insert().values(
                    data_version_id=candidate_id,
                    version_key=f"candidate-{batch_id}",
                    origin_batch_id=batch_id,
                    schema_version=batch["schema_version"],
                    source_system=batch["source_system"],
                    session_mode=batch["session_mode"],
                    data_date_start=min(item["business_date"] for item in rows),
                    data_date_end=max(item["business_date"] for item in rows),
                    source_exported_at=batch["source_exported_at"],
                    received_at=batch["received_at"],
                    visibility_state="candidate",
                    published_at=None,
                    retired_at=None,
                    rejection_reason_code=None,
                    created_at=current_time,
                )
            )
            self._insert_checkpoint(
                connection,
                task_id,
                CANDIDATE_VERSION_ALLOCATED,
                _checkpoint_fingerprint(
                    manifest_fingerprint, candidate_id, CANDIDATE_VERSION_ALLOCATED[1]
                ),
                checkpoint_summary(candidate_data_version_id=candidate_id),
                current_time,
            )
            connection.execute(
                _domain_fact_table(kind).insert(),
                [
                    {
                        **_domain_fact_row_values(kind, candidate_id, item),
                        "created_at": current_time,
                    }
                    for item in rows
                ],
            )
            self._insert_checkpoint(
                connection,
                task_id,
                staged_checkpoint,
                _checkpoint_fingerprint(manifest_fingerprint, candidate_id, staged_checkpoint[1]),
                _single_entity_checkpoint_summary(kind, len(rows)),
                current_time,
            )
            self._insert_checkpoint(
                connection,
                task_id,
                RECONCILIATION_PASSED,
                _checkpoint_fingerprint(
                    manifest_fingerprint, candidate_id, RECONCILIATION_PASSED[1]
                ),
                _single_entity_checkpoint_summary(kind, len(rows)),
                current_time,
            )
        return candidate_id

    def _stage_retail_candidate(
        self,
        batch: dict[str, object],
        task_id: str,
        claim_token: str,
        manifest_fingerprint: str,
        products: list[dict[str, object]],
        orders: list[dict[str, object]],
        current_time: datetime,
    ) -> str:
        candidate_id = str(uuid4())
        batch_id = str(batch["batch_id"])
        is_daily_snapshot = batch["batch_type"] == "DAILY_PARTITION_SNAPSHOT"
        with self.engine.begin() as connection:
            transitioned = connection.execute(
                update(import_task)
                .where(
                    import_task.c.task_id == task_id,
                    import_task.c.state == "validating",
                    import_task.c.claim_token == claim_token,
                )
                .values(state="processing", state_changed_at=current_time)
            )
            if transitioned.rowcount != 1:
                raise WorkerClaimLost()
            connection.execute(
                data_version.insert().values(
                    data_version_id=candidate_id,
                    version_key=f"candidate-{batch_id}",
                    origin_batch_id=batch_id,
                    schema_version=batch["schema_version"],
                    source_system=catalog_version_source(str(batch["source_system"]))
                    if batch["schema_version"] == PRODUCT_CATALOG_SCHEMA
                    else batch["source_system"],
                    session_mode=batch["session_mode"],
                    data_date_start=min((item["business_date"] for item in orders), default=None),
                    data_date_end=max((item["business_date"] for item in orders), default=None),
                    source_exported_at=batch["source_exported_at"],
                    received_at=batch["received_at"],
                    visibility_state="candidate",
                    published_at=None,
                    retired_at=None,
                    rejection_reason_code=None,
                    created_at=current_time,
                )
            )
            self._insert_checkpoint(
                connection,
                task_id,
                CANDIDATE_VERSION_ALLOCATED,
                _checkpoint_fingerprint(
                    manifest_fingerprint, candidate_id, CANDIDATE_VERSION_ALLOCATED[1]
                ),
                checkpoint_summary(candidate_data_version_id=candidate_id),
                current_time,
            )
            product_keys = self._upsert_products(
                connection, str(batch["source_system"]), products, current_time
            )
            prior_daily_version_id = None
            if is_daily_snapshot:
                prior_daily_version_id = connection.execute(
                    select(data_version.c.data_version_id).where(
                        data_version.c.source_system == batch["source_system"],
                        data_version.c.visibility_state == "published",
                        data_version.c.retired_at.is_(None),
                    )
                ).scalar_one_or_none()
            connection.execute(
                product_snapshot.insert(),
                [
                    {
                        "product_snapshot_id": str(uuid4()),
                        "data_version_id": candidate_id,
                        "product_key": product_keys[str(item["source_product_id"])],
                        **{key: value for key, value in item.items() if key != "source_product_id"},
                        "created_at": current_time,
                    }
                    for item in products
                ],
            )
            self._insert_checkpoint(
                connection,
                task_id,
                PRODUCT_SNAPSHOT_STAGED,
                _checkpoint_fingerprint(
                    manifest_fingerprint, candidate_id, PRODUCT_SNAPSHOT_STAGED[1]
                ),
                checkpoint_summary(product_count=len(products)),
                current_time,
            )
            if orders:
                connection.execute(
                    order_detail_fact.insert(),
                    [
                        {
                            "order_detail_fact_id": str(uuid4()),
                            "data_version_id": candidate_id,
                            "product_key": product_keys[str(item["source_product_id"])],
                            **{
                                key: value
                                for key, value in item.items()
                                if key != "source_product_id"
                            },
                            "created_at": current_time,
                        }
                        for item in orders
                    ],
                )
            if prior_daily_version_id is not None:
                self._copy_prior_daily_partitions(
                    connection,
                    prior_data_version_id=str(prior_daily_version_id),
                    candidate_data_version_id=candidate_id,
                    replaced_business_date=batch["business_date_start"],
                    replaced_product_keys=set(product_keys.values()),
                    current_time=current_time,
                )
                data_date_range = connection.execute(
                    select(
                        func.min(order_detail_fact.c.business_date),
                        func.max(order_detail_fact.c.business_date),
                    ).where(order_detail_fact.c.data_version_id == candidate_id)
                ).one()
                connection.execute(
                    update(data_version)
                    .where(data_version.c.data_version_id == candidate_id)
                    .values(data_date_start=data_date_range[0], data_date_end=data_date_range[1])
                )
            if orders:
                self._insert_checkpoint(
                    connection,
                    task_id,
                    ORDER_FACTS_STAGED,
                    _checkpoint_fingerprint(
                        manifest_fingerprint, candidate_id, ORDER_FACTS_STAGED[1]
                    ),
                    checkpoint_summary(order_detail_count=len(orders)),
                    current_time,
                )
            self._insert_checkpoint(
                connection,
                task_id,
                RECONCILIATION_PASSED,
                _checkpoint_fingerprint(
                    manifest_fingerprint, candidate_id, RECONCILIATION_PASSED[1]
                ),
                checkpoint_summary(product_count=len(products), order_detail_count=len(orders)),
                current_time,
            )
        return candidate_id

    @staticmethod
    def _copy_prior_daily_partitions(
        connection,
        *,
        prior_data_version_id: str,
        candidate_data_version_id: str,
        replaced_business_date,
        replaced_product_keys: set[str],
        current_time: datetime,
    ) -> None:
        """Carry forward untouched partitions into the next daily snapshot version."""
        prior_products = connection.execute(
            select(product_snapshot).where(
                product_snapshot.c.data_version_id == prior_data_version_id
            )
        ).mappings()
        product_rows = [
            {
                "product_snapshot_id": str(uuid4()),
                "data_version_id": candidate_data_version_id,
                "product_key": row["product_key"],
                "product_name": row["product_name"],
                "category_name": row["category_name"],
                "listed_price": row["listed_price"],
                "product_status": row["product_status"],
                "department_name": row["department_name"],
                "created_at": current_time,
            }
            for row in prior_products
            if str(row["product_key"]) not in replaced_product_keys
        ]
        if product_rows:
            connection.execute(product_snapshot.insert(), product_rows)
        prior_orders = connection.execute(
            select(order_detail_fact).where(
                order_detail_fact.c.data_version_id == prior_data_version_id,
                order_detail_fact.c.business_date != replaced_business_date,
            )
        ).mappings()
        order_rows = [
            {
                "order_detail_fact_id": str(uuid4()),
                "data_version_id": candidate_data_version_id,
                "source_order_detail_id": row["source_order_detail_id"],
                "source_order_id": row["source_order_id"],
                "product_key": row["product_key"],
                "ordered_at_local": row["ordered_at_local"],
                "business_date": row["business_date"],
                "order_status": row["order_status"],
                "is_formal_sales_status": row["is_formal_sales_status"],
                "item_quantity": row["item_quantity"],
                "original_unit_price": row["original_unit_price"],
                "gross_sales_amount": row["gross_sales_amount"],
                "discount_amount": row["discount_amount"],
                "recorded_sales_amount": row["recorded_sales_amount"],
                "recorded_profit_amount": row["recorded_profit_amount"],
                "created_at": current_time,
            }
            for row in prior_orders
        ]
        if order_rows:
            connection.execute(order_detail_fact.insert(), order_rows)

    @staticmethod
    def _upsert_products(
        connection, source_system: str, products, current_time: datetime
    ) -> dict[str, str]:
        product_ids = [str(item["source_product_id"]) for item in products]
        known = {
            row["source_product_id"]: row["product_key"]
            for row in connection.execute(
                select(product.c.source_product_id, product.c.product_key).where(
                    product.c.source_system == source_system,
                    product.c.source_product_id.in_(product_ids),
                )
            ).mappings()
        }
        missing = [product_id for product_id in product_ids if product_id not in known]
        if missing:
            connection.execute(
                product.insert(),
                [
                    {
                        "product_key": str(uuid4()),
                        "source_system": source_system,
                        "source_product_id": product_id,
                        "created_at": current_time,
                        "retired_at": None,
                    }
                    for product_id in missing
                ],
            )
            known.update(
                {
                    row["source_product_id"]: row["product_key"]
                    for row in connection.execute(
                        select(product.c.source_product_id, product.c.product_key).where(
                            product.c.source_system == source_system,
                            product.c.source_product_id.in_(missing),
                        )
                    ).mappings()
                }
            )
        return known

    def _finish_indexing(
        self,
        task_id: str,
        claim_token: str,
        manifest_fingerprint: str,
        current_time: datetime,
    ) -> None:
        with self.engine.begin() as connection:
            transitioned = connection.execute(
                update(import_task)
                .where(
                    import_task.c.task_id == task_id,
                    import_task.c.state == "processing",
                    import_task.c.claim_token == claim_token,
                )
                .values(state="indexing", state_changed_at=current_time)
            )
            if transitioned.rowcount != 1:
                raise WorkerClaimLost()
            self._insert_checkpoint(
                connection,
                task_id,
                INDEX_REQUIREMENT_DECIDED,
                _checkpoint_fingerprint(
                    manifest_fingerprint, task_id, INDEX_REQUIREMENT_DECIDED[1]
                ),
                checkpoint_summary(index_required=False),
                current_time,
            )
            self._insert_checkpoint(
                connection,
                task_id,
                INDEX_VERIFIED_OR_NA,
                _checkpoint_fingerprint(manifest_fingerprint, task_id, INDEX_VERIFIED_OR_NA[1]),
                checkpoint_summary(index_result="not_applicable_no_authorized_documents"),
                current_time,
            )

    def _record_checkpoint(
        self,
        task_id: str,
        checkpoint: tuple[int, str],
        input_fingerprint: str,
        summary: dict[str, int | bool | str],
        current_time: datetime,
    ) -> None:
        with self.engine.begin() as connection:
            self._insert_checkpoint(
                connection, task_id, checkpoint, input_fingerprint, summary, current_time
            )

    @staticmethod
    def _insert_checkpoint(
        connection,
        task_id: str,
        checkpoint: tuple[int, str],
        input_fingerprint: str,
        summary: dict[str, int | bool | str],
        current_time: datetime,
    ) -> None:
        existing = connection.execute(
            select(import_task_checkpoint.c.checkpoint_id).where(
                import_task_checkpoint.c.task_id == task_id,
                import_task_checkpoint.c.sequence_no == checkpoint[0],
            )
        ).scalar_one_or_none()
        if existing is not None:
            return
        connection.execute(
            import_task_checkpoint.insert().values(
                checkpoint_id=str(uuid4()),
                task_id=task_id,
                checkpoint_key=checkpoint[1],
                sequence_no=checkpoint[0],
                input_fingerprint=input_fingerprint,
                handler_version=CHECKPOINT_HANDLER_VERSION,
                summary_json=summary,
                completed_at=current_time,
            )
        )

    def _fail(
        self,
        task_id: str,
        claim_token: str,
        state: str,
        failure_code: str,
        current_time: datetime,
    ) -> bool:
        with self.engine.begin() as connection:
            failed = connection.execute(
                update(import_task)
                .where(
                    import_task.c.task_id == task_id,
                    import_task.c.claim_token == claim_token,
                    import_task.c.state.in_(("validating", "processing", "indexing")),
                )
                .values(
                    state="failed",
                    state_changed_at=current_time,
                    finished_at=current_time,
                    failed_from_state=state,
                    failure_code=failure_code,
                    claim_token=None,
                    claim_expires_at=None,
                )
            )
        return failed.rowcount == 1

    def _create_recovery_attempt(
        self, failed_task_id: str, failure_code: str, current_time: datetime
    ) -> str | None:
        """为短暂故障新建至多两次尝试；失败任务本身永不回跳。"""
        if failure_code not in TRANSIENT_FAILURE_CODES:
            return None
        try:
            with self.engine.begin() as connection:
                failed_task = (
                    connection.execute(
                        select(import_task).where(import_task.c.task_id == failed_task_id)
                    )
                    .mappings()
                    .one_or_none()
                )
                if (
                    failed_task is None
                    or failed_task["state"] != "failed"
                    or failed_task["failure_code"] != failure_code
                    or int(failed_task["attempt_no"]) >= MAX_IMPORT_ATTEMPTS
                ):
                    return None
                batch_id = str(failed_task["batch_id"])
                published_version = connection.execute(
                    select(data_version.c.data_version_id).where(
                        data_version.c.origin_batch_id == batch_id,
                        data_version.c.visibility_state == "published",
                    )
                ).scalar_one_or_none()
                if published_version is not None:
                    return None
                active_task = connection.execute(
                    select(import_task.c.task_id).where(
                        import_task.c.batch_id == batch_id,
                        import_task.c.state.in_(
                            ("pending", "validating", "processing", "indexing")
                        ),
                    )
                ).scalar_one_or_none()
                if active_task is not None:
                    return None
                file_count, total_byte_count = connection.execute(
                    select(
                        func.count(import_file.c.import_file_id),
                        func.coalesce(func.sum(import_file.c.byte_size), 0),
                    ).where(import_file.c.batch_id == batch_id)
                ).one()
                retry_task_id = str(uuid4())
                retry_attempt_no = int(failed_task["attempt_no"]) + 1
                connection.execute(
                    import_task.insert().values(
                        task_id=retry_task_id,
                        correlation_id=failed_task["correlation_id"],
                        batch_id=batch_id,
                        attempt_no=retry_attempt_no,
                        recovered_from_task_id=failed_task_id,
                        manifest_fingerprint=failed_task["manifest_fingerprint"],
                        task_type=failed_task["task_type"],
                        state="pending",
                        created_at=current_time,
                        state_changed_at=current_time,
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
                        created_by_user_id=failed_task["created_by_user_id"],
                    )
                )
                self._insert_checkpoint(
                    connection,
                    retry_task_id,
                    MANIFEST_LOCKED,
                    str(failed_task["manifest_fingerprint"]),
                    checkpoint_summary(
                        file_count=int(file_count), total_byte_count=int(total_byte_count)
                    ),
                    current_time,
                )
        except IntegrityError:
            return None
        return retry_task_id

    def _quarantine_permanent_failure(
        self, task_id: str, failure_code: str, current_time: datetime
    ) -> None:
        """保存安全报告，并将正常登记的私有输入原子移入隔离区。"""
        category, user_message, recommended_action = _failure_report_details(failure_code)
        self._record_failure_report(
            task_id, failure_code, category, user_message, recommended_action, current_time
        )
        with self.engine.connect() as connection:
            files = (
                connection.execute(
                    select(import_file)
                    .join(import_task, import_task.c.batch_id == import_file.c.batch_id)
                    .where(import_task.c.task_id == task_id)
                    .order_by(import_file.c.import_file_id)
                )
                .mappings()
                .all()
            )
        moves: list[tuple[str, Path, Path]] = []
        try:
            self.quarantine_root.mkdir(mode=0o700, parents=True, exist_ok=True)
            for file_record in files:
                if file_record["storage_state"] != "incoming":
                    continue
                source = (self.private_root / str(file_record["storage_key"])).resolve()
                if source.parent != self.incoming_root or not source.is_file():
                    continue
                destination = self.quarantine_root / f"{uuid4()}{source.suffix.lower()}"
                os.replace(source, destination)
                moves.append((str(file_record["import_file_id"]), source, destination))
            if not moves:
                return
            with self.engine.begin() as connection:
                for import_file_id, _, destination in moves:
                    connection.execute(
                        update(import_file)
                        .where(import_file.c.import_file_id == import_file_id)
                        .values(
                            storage_key=f"quarantine/{destination.name}",
                            storage_state="quarantined",
                            quarantined_at=current_time,
                        )
                    )
        except (OSError, SQLAlchemyError):
            for _, source, destination in reversed(moves):
                try:
                    if destination.is_file():
                        os.replace(destination, source)
                except OSError:
                    pass

    def _record_failure_report(
        self,
        task_id: str,
        failure_code: str,
        category: str,
        user_message: str,
        recommended_action: str,
        current_time: datetime,
    ) -> None:
        with self.engine.begin() as connection:
            existing = connection.execute(
                select(import_failure_report.c.failure_report_id).where(
                    import_failure_report.c.task_id == task_id
                )
            ).scalar_one_or_none()
            if existing is None:
                connection.execute(
                    import_failure_report.insert().values(
                        failure_report_id=str(uuid4()),
                        task_id=task_id,
                        failure_code=failure_code,
                        error_category=category,
                        user_message=user_message,
                        recommended_action=recommended_action,
                        created_at=current_time,
                    )
                )


def _domain_fact_table(kind: str) -> Table:
    """阶段 14：域实体种类 → 事实表（只读固定映射，不接收外部输入）。"""
    return {
        "EXPENSE_DETAIL": expense_detail_fact,
        "LEAD_DETAIL": lead_pipeline_fact,
        "REFUND_DETAIL": refund_detail_fact,
        "INVENTORY_SNAPSHOT": inventory_snapshot_fact,
    }[kind]


def _single_entity_checkpoint_summary(kind: str, record_count: int) -> dict[str, int | bool | str]:
    """库存快照与既有域事实分别使用可读、固定的安全计数键。"""
    if kind == "INVENTORY_SNAPSHOT":
        return checkpoint_summary(inventory_snapshot_count=record_count)
    return checkpoint_summary(domain_record_count=record_count)


def _domain_fact_row_values(kind: str, data_version_id: str, item: dict[str, object]) -> dict:
    """把域映射行转成事实表插入行（主键、版本归属与业务字段同表约定）。"""
    common = {"data_version_id": data_version_id}
    if kind == "EXPENSE_DETAIL":
        return {
            "expense_detail_fact_id": str(uuid4()),
            **common,
            "source_expense_id": str(item["source_expense_id"]),
            "expense_category": str(item["expense_category"]),
            "department_name": str(item["department_name"]),
            "expense_status": str(item["expense_status"]),
            "is_formal_expense_status": bool(item["is_formal_expense_status"]),
            "applied_at_local": item["applied_at_local"],
            "business_date": item["business_date"],
            "recorded_expense_amount": item["recorded_expense_amount"],
        }
    if kind == "LEAD_DETAIL":
        return {
            "lead_pipeline_fact_id": str(uuid4()),
            **common,
            "source_lead_id": str(item["source_lead_id"]),
            "lead_stage": str(item["lead_stage"]),
            "source_channel": str(item["source_channel"]),
            "owner_region": str(item["owner_region"]),
            "lead_status": str(item["lead_status"]),
            "is_formal_lead_status": bool(item["is_formal_lead_status"]),
            "created_at_local": item["created_at_local"],
            "business_date": item["business_date"],
            "pipeline_amount": item["pipeline_amount"],
        }
    if kind == "INVENTORY_SNAPSHOT":
        return {
            "inventory_snapshot_fact_id": str(uuid4()),
            **common,
            "source_product_id": str(item["source_product_id"]),
            "snapshot_at_local": item["snapshot_at_local"],
            "business_date": item["business_date"],
            "available_stock": item["available_stock"],
            "locked_stock": item["locked_stock"],
            "in_transit_stock": item["in_transit_stock"],
        }
    return {
        "refund_detail_fact_id": str(uuid4()),
        **common,
        "source_refund_id": str(item["source_refund_id"]),
        "source_order_id": str(item["source_order_id"]),
        "refund_status": str(item["refund_status"]),
        "refund_reason_code": str(item["refund_reason_code"]),
        "applied_at_local": item["applied_at_local"],
        "business_date": item["business_date"],
        "refund_amount": item["refund_amount"],
    }


def _required(row: dict[str, str], key: str) -> str:
    value = row.get(key, "").strip()
    if not value:
        raise IngestionError("REQUIRED_FIELD_MISSING")
    return value


def _integer(row: dict[str, str], key: str) -> int:
    try:
        value = int(_required(row, key))
    except ValueError as error:
        raise IngestionError("INTEGER_FIELD_INVALID") from error
    return value


def _money(row: dict[str, str], key: str, *, allow_negative: bool = False) -> Decimal:
    try:
        value = Decimal(_required(row, key))
    except (InvalidOperation, ValueError) as error:
        raise IngestionError("MONEY_FIELD_INVALID") from error
    if not value.is_finite() or (value < 0 and not allow_negative):
        raise IngestionError("MONEY_FIELD_INVALID")
    return value


def _local_datetime(row: dict[str, str], key: str) -> datetime:
    try:
        value = datetime.fromisoformat(_required(row, key))
    except ValueError as error:
        raise IngestionError("DATETIME_FIELD_INVALID") from error
    return value.replace(tzinfo=None)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _money_close(left: Decimal, right: Decimal) -> bool:
    """DataCo 已确认金额展示精度为最多两分误差，其他合同仍使用精确关系。"""
    return abs(left - right) <= Decimal("0.02")


def _checkpoint_fingerprint(manifest_fingerprint: str, reference: str, checkpoint_key: str) -> str:
    payload = f"{manifest_fingerprint}\x1f{reference}\x1f{checkpoint_key}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _failure_report_details(failure_code: str) -> tuple[str, str, str]:
    if failure_code in _FAILURE_REPORTS:
        return _FAILURE_REPORTS[failure_code]
    if failure_code in _DATA_FORMAT_FAILURE_CODES:
        return (
            "data_format",
            "导入文件不符合当前格式或字段规则，无法继续处理。",
            "核对模板、字段和数据类型后，重新导出并提交。",
        )
    return (
        "import_contract",
        "当前导入批次不符合系统接入规则，无法继续处理。",
        "核对来源、授权范围和导入要求后，重新提交新的批次。",
    )


def service_from_environment() -> IngestionWorker:
    """只允许完整 Pilot 环境启动真实文件 Worker。"""
    load_dotenv()
    if os.getenv("QA_CORE_ENV", "").strip().lower() != "pilot":
        raise RuntimeError("INGESTION_WORKER_NOT_CONFIGURED")
    if os.getenv("QA_CORE_TESTING", "false").strip().lower() == "true":
        raise RuntimeError("INGESTION_WORKER_NOT_CONFIGURED")
    database_url = os.getenv("QA_CORE_DATABASE_URL", "").strip()
    private_root = os.getenv("QA_CORE_PRIVATE_ROOT", "").strip()
    if not database_url or not private_root:
        raise RuntimeError("INGESTION_WORKER_NOT_CONFIGURED")
    from app.runtime_reliability import create_runtime_engine

    return IngestionWorker(create_runtime_engine(database_url), Path(private_root))
