# =============================================================================
# QA Core 模块说明：backend/app/import_preview.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""无持久化的导入预检：只返回模板映射与聚合质量结论。"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from io import StringIO

from fastapi import UploadFile

from app.import_admission import ALLOWED_ENTITY_KINDS, ImportAdmissionError, _validated_suffix
from app.ingestion_worker import (
    DATACO_ORDER_HEADERS,
    DATACO_PRODUCT_HEADERS,
    EXPENSE_HEADERS,
    FORBIDDEN_FIELD_NAMES,
    INVENTORY_HEADERS,
    LEAD_HEADERS,
    MANUAL_INVENTORY_SCHEMA_VERSION,
    MANUAL_RETAIL_SCHEMA_VERSION,
    ORDER_HEADERS,
    PRODUCT_HEADERS,
    PUBLIC_SYNTHETIC_SCHEMA_VERSION,
    REFUND_HEADERS,
)

MAX_PREVIEW_BYTES = 256 * 1024
MAX_PREVIEW_ROWS = 50


class ImportPreviewError(ValueError):
    """预检只使用稳定错误码，不携带上传内容。"""


@dataclass(frozen=True)
class ImportPreviewFileResult:
    entity_kind: str
    expected_field_count: int
    present_expected_field_count: int
    missing_field_count: int
    unexpected_field_count: int
    sampled_row_count: int
    content_truncated: bool
    preview_state: str


@dataclass(frozen=True)
class ImportPreviewResult:
    valid: bool
    dry_run: bool
    file_results: tuple[ImportPreviewFileResult, ...]
    quality_checks: tuple[str, ...]
    publish_checkpoint: str


_EXPECTED_HEADERS: dict[tuple[str, str], set[str]] = {
    (PUBLIC_SYNTHETIC_SCHEMA_VERSION, "PRODUCT_MASTER"): PRODUCT_HEADERS,
    (PUBLIC_SYNTHETIC_SCHEMA_VERSION, "ORDER_DETAIL"): ORDER_HEADERS,
    (PUBLIC_SYNTHETIC_SCHEMA_VERSION, "EXPENSE_DETAIL"): EXPENSE_HEADERS,
    (PUBLIC_SYNTHETIC_SCHEMA_VERSION, "LEAD_DETAIL"): LEAD_HEADERS,
    (PUBLIC_SYNTHETIC_SCHEMA_VERSION, "REFUND_DETAIL"): REFUND_HEADERS,
    (MANUAL_RETAIL_SCHEMA_VERSION, "PRODUCT_MASTER"): PRODUCT_HEADERS,
    (MANUAL_RETAIL_SCHEMA_VERSION, "ORDER_DETAIL"): ORDER_HEADERS,
    (MANUAL_INVENTORY_SCHEMA_VERSION, "INVENTORY_SNAPSHOT"): INVENTORY_HEADERS,
    ("dataco-v1-processed", "PRODUCT_MASTER"): DATACO_PRODUCT_HEADERS,
    ("dataco-v1-processed", "ORDER_DETAIL"): DATACO_ORDER_HEADERS,
}


async def preview_import_files(
    *,
    files: list[UploadFile],
    entity_kinds: list[str],
    schema_version: str,
) -> ImportPreviewResult:
    """读取受限 CSV 片段；不落盘、不建批次、不写日志或数据库。"""
    if not files or len(files) != len(entity_kinds) or len(files) > 10:
        raise ImportPreviewError("PREVIEW_FILE_PAIR_REJECTED")
    if not schema_version.strip() or len(schema_version) > 64:
        raise ImportPreviewError("PREVIEW_SCHEMA_VERSION_REJECTED")

    results = []
    checks = {"PREVIEW_NOT_PERSISTED", "PUBLICATION_REQUIRES_WORKER_CHECKPOINTS"}
    all_valid = True
    seen_kinds: set[str] = set()
    for upload, entity_kind in zip(files, entity_kinds, strict=True):
        if entity_kind not in ALLOWED_ENTITY_KINDS or entity_kind in seen_kinds:
            raise ImportPreviewError("PREVIEW_ENTITY_KIND_REJECTED")
        seen_kinds.add(entity_kind)
        if (upload.filename or "").lower().endswith(".xlsx"):
            raise ImportPreviewError("PREVIEW_CSV_REQUIRED")
        try:
            _validated_suffix(upload.filename or "")
        except ImportAdmissionError as error:
            raise ImportPreviewError("PREVIEW_UPLOAD_TYPE_REJECTED") from error

        expected = _EXPECTED_HEADERS.get((schema_version, entity_kind))
        if expected is None:
            raise ImportPreviewError("PREVIEW_SCHEMA_NOT_SUPPORTED")
        payload = await upload.read(MAX_PREVIEW_BYTES + 1)
        if not payload:
            results.append(
                ImportPreviewFileResult(
                    entity_kind=entity_kind,
                    expected_field_count=len(expected),
                    present_expected_field_count=0,
                    missing_field_count=len(expected),
                    unexpected_field_count=0,
                    sampled_row_count=0,
                    content_truncated=False,
                    preview_state="rejected",
                )
            )
            checks.add("EMPTY_FILE")
            all_valid = False
            continue
        truncated = len(payload) > MAX_PREVIEW_BYTES
        if truncated:
            payload = payload[:MAX_PREVIEW_BYTES]
            checks.add("PREVIEW_SAMPLE_TRUNCATED")
        try:
            text = payload.decode("utf-8-sig")
            rows = list(csv.reader(StringIO(text), strict=True))
        except (UnicodeDecodeError, csv.Error) as error:
            raise ImportPreviewError("PREVIEW_CSV_PARSE_REJECTED") from error
        if not rows or not rows[0]:
            raise ImportPreviewError("PREVIEW_HEADER_REQUIRED")
        headers = {item.strip() for item in rows[0] if item.strip()}
        sensitive = {item.casefold() for item in headers} & FORBIDDEN_FIELD_NAMES
        missing = expected - headers
        unexpected = headers - expected
        state = "ready"
        if sensitive:
            state = "rejected"
            checks.add("SENSITIVE_FIELD_REJECTED")
        elif missing or unexpected:
            state = "needs_mapping"
            checks.add("SCHEMA_MAPPING_INCOMPLETE")
        else:
            checks.add("SCHEMA_MAPPING_COMPLETE")
        valid = state == "ready"
        all_valid = all_valid and valid
        results.append(
            ImportPreviewFileResult(
                entity_kind=entity_kind,
                expected_field_count=len(expected),
                present_expected_field_count=len(expected & headers),
                missing_field_count=len(missing),
                unexpected_field_count=len(unexpected),
                sampled_row_count=min(max(len(rows) - 1, 0), MAX_PREVIEW_ROWS),
                content_truncated=truncated,
                preview_state=state,
            )
        )

    if {"PRODUCT_MASTER", "ORDER_DETAIL"} & seen_kinds and seen_kinds != {
        "PRODUCT_MASTER",
        "ORDER_DETAIL",
    }:
        all_valid = False
        checks.add("RETAIL_FILE_PAIR_REQUIRED")
    if len(seen_kinds) > 1 and not {"PRODUCT_MASTER", "ORDER_DETAIL"}.issubset(seen_kinds):
        all_valid = False
        checks.add("DOMAIN_FILES_MUST_BE_SUBMITTED_SEPARATELY")
    return ImportPreviewResult(
        valid=all_valid,
        dry_run=True,
        file_results=tuple(results),
        quality_checks=tuple(sorted(checks)),
        publish_checkpoint="预检不写入；提交后必须完成 Worker 字段/主键/对账/索引检查点并原子发布。",
    )
