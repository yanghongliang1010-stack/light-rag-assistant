"""数据库商品目录；手工编辑和导入发布共用同一身份与并发门禁。"""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import case, func, inspect, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.catalog_csv import (
    DEFAULT_CATALOG_SOURCE,
    FIELD_TO_ENTRY,
    PRODUCT_CATALOG_SCHEMA,
    CatalogError,
    parse_catalog_csv,
)
from app.catalog_models import (
    catalog_change,
    catalog_entry,
    catalog_head,
    catalog_import_plan,
    catalog_mutation,
    catalog_preview,
)
from app.import_models import (
    data_version,
    import_batch,
    import_file,
    import_task,
    inventory_snapshot_fact,
    order_detail_fact,
    product,
    product_snapshot,
)


def catalog_ready(engine):
    return inspect(engine).has_table("catalog_import_plan")


def catalog_version_source(source):
    """目录批次拥有独立发布头，不退休同来源的销量版本。"""
    return "catalog__" + sha256(source.encode()).hexdigest()[:40]


def current_revision(connection):
    revision = connection.execute(
        select(catalog_head.c.revision).where(catalog_head.c.head_id == 1)
    ).scalar_one_or_none()
    if revision is None:
        with connection.begin_nested():
            connection.execute(catalog_head.insert().values(head_id=1, revision=0))
        return 0
    return int(revision)


def advance_revision(connection, expected):
    result = connection.execute(
        update(catalog_head)
        .where(catalog_head.c.head_id == 1, catalog_head.c.revision == expected)
        .values(revision=expected + 1)
    )
    if result.rowcount != 1:
        raise CatalogError("商品目录已更新，请重新预览或刷新后再保存。", 409)
    return expected + 1


def validate_source(source):
    source = source.strip()
    if (
        not source.strip()
        or len(source) > 64
        or source.startswith("catalog__")
        or any(ord(c) < 32 for c in source)
    ):
        raise CatalogError("来源标识无效，请选择已登记来源。")
    return source.strip()


def _utc(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _entry_changes(prior, values):
    return [field for field, value in values.items() if prior is None or prior[field] != value]


def write_entry(connection, key, values, *, actor, origin, revision, now, batch_id=None):
    prior = (
        connection.execute(select(catalog_entry).where(catalog_entry.c.product_key == key))
        .mappings()
        .one_or_none()
    )
    changes = _entry_changes(prior, values)
    if not changes:
        return "unchanged"
    row_version = int(prior["row_version"]) + 1 if prior else 1
    values = {
        **values,
        "row_version": row_version,
        "origin": origin,
        "origin_batch_id": batch_id,
        "updated_at": now,
    }
    if prior:
        result = connection.execute(
            update(catalog_entry)
            .where(
                catalog_entry.c.product_key == key,
                catalog_entry.c.row_version == prior["row_version"],
            )
            .values(**values)
        )
        if result.rowcount != 1:
            raise CatalogError("商品已被更新，请刷新后再保存。", 409)
    else:
        connection.execute(catalog_entry.insert().values(product_key=key, **values))
    connection.execute(
        catalog_change.insert().values(
            change_id=str(uuid4()),
            product_key=key,
            revision=revision,
            row_version=row_version,
            actor_user_id=actor,
            action="update" if prior else "create",
            changed_fields=changes,
            created_at=now,
        )
    )
    return "updated" if prior else "created"


def identity(connection, source, identifier, now):
    key = connection.execute(
        select(product.c.product_key).where(
            product.c.source_system == source, product.c.source_product_id == identifier
        )
    ).scalar_one_or_none()
    if key is None:
        key = str(uuid4())
        connection.execute(
            product.insert().values(
                product_key=key,
                source_system=source,
                source_product_id=identifier,
                created_at=now,
                retired_at=None,
            )
        )
    return key


class CatalogService:
    def __init__(self, engine):
        self.engine = engine

    def revision(self):
        with self.engine.begin() as connection:
            return current_revision(connection)

    def list(self, keyword="", source="", *, batch_id=""):
        with self.engine.connect() as connection:
            query = select(
                catalog_entry, product.c.source_product_id, product.c.source_system
            ).join(product, catalog_entry.c.product_key == product.c.product_key)
            if keyword:
                # Literal substring matching: %, _ are user text rather than SQL wildcards.
                query = query.where(
                    or_(
                        catalog_entry.c.name.contains(keyword, autoescape=True),
                        product.c.source_product_id.contains(keyword, autoescape=True),
                    )
                )
            if source:
                query = query.where(product.c.source_system == source)
            if batch_id:
                keys = connection.execute(
                    select(catalog_import_plan.c.product_keys).where(
                        catalog_import_plan.c.batch_id == batch_id
                    )
                ).scalar_one_or_none()
                if keys is None:
                    keys = list(
                        connection.execute(
                            select(product_snapshot.c.product_key)
                            .join(data_version)
                            .where(
                                data_version.c.origin_batch_id == batch_id,
                                data_version.c.visibility_state == "published",
                            )
                        ).scalars()
                    )
                query = query.where(catalog_entry.c.product_key.in_(keys))
            rows = list(
                connection.execute(
                    query.order_by(catalog_entry.c.updated_at.desc(), product.c.source_product_id)
                ).mappings()
            )
            inventories, sales = {}, {}
            sources = {r["source_system"] for r in rows}
            for business_source in sources:
                # The existing manual profiles are the registered sources of this one workspace.
                inventory_source = (
                    "manual_inventory_csv"
                    if business_source == DEFAULT_CATALOG_SOURCE
                    else business_source
                )
                records = connection.execute(
                    select(inventory_snapshot_fact)
                    .join(data_version)
                    .where(
                        data_version.c.source_system == inventory_source,
                        data_version.c.visibility_state == "published",
                        data_version.c.retired_at.is_(None),
                    )
                    .order_by(inventory_snapshot_fact.c.snapshot_at_local.desc())
                ).mappings()
                for r in records:
                    inventories.setdefault(
                        (business_source, r["source_product_id"]),
                        (r["available_stock"], r["snapshot_at_local"]),
                    )
            if rows:
                aggregates = connection.execute(
                    select(
                        order_detail_fact.c.product_key,
                        func.sum(
                            case(
                                (
                                    order_detail_fact.c.is_formal_sales_status.is_(True),
                                    order_detail_fact.c.item_quantity,
                                ),
                                else_=0,
                            )
                        ).label("quantity"),
                    )
                    .join(data_version)
                    .where(
                        data_version.c.visibility_state == "published",
                        data_version.c.retired_at.is_(None),
                        order_detail_fact.c.product_key.in_([r["product_key"] for r in rows]),
                    )
                    .group_by(order_detail_fact.c.product_key)
                ).mappings()
                sales = {r["product_key"]: int(r["quantity"]) for r in aggregates}
            return [
                self._record(
                    r,
                    inventories.get((r["source_system"], r["source_product_id"])),
                    sales.get(r["product_key"]),
                )
                for r in rows
            ]

    @staticmethod
    def _record(row, stock, sales):
        return {
            "product_key": row["product_key"],
            "product_id": row["source_product_id"],
            "source_system": row["source_system"],
            "name": row["name"],
            "category_name": row["category_name"],
            "price": float(row["price"]),
            "status": row["status"],
            "description": row["description"],
            "department_name": row["department_name"],
            "row_version": row["row_version"],
            "origin": row["origin"],
            "origin_batch_id": row["origin_batch_id"],
            "updated_at": _utc(row["updated_at"]).isoformat(),
            "stock": stock[0] if stock else None,
            "stock_snapshot_at": stock[1].isoformat() if stock else None,
            "sales": sales,
        }

    def get(self, identifier):
        rows = self.list()
        exact = next((r for r in rows if r["product_key"] == identifier), None)
        if exact:
            return exact
        matches = [r for r in rows if r["product_id"] == identifier]
        if len(matches) > 1:
            raise CatalogError("相同编号存在多个来源，请从商品列表选择具体商品。", 409)
        if not matches:
            raise CatalogError("未找到商品。", 404)
        return matches[0]

    def save(self, payload, actor, *, key=None, idempotency_key=""):
        now = datetime.now(UTC)
        source = validate_source(payload.get("source_system", DEFAULT_CATALOG_SOURCE))
        values = {
            field: payload.get(field, default)
            for field, default in [
                ("name", ""),
                ("category_name", "未分类"),
                ("price", None),
                ("status", "在售"),
                ("department_name", "未分配"),
                ("description", ""),
            ]
        }
        values["price"] = Decimal(str(values["price"]))
        fingerprint = sha256(
            json.dumps(
                {"key": key, **payload}, sort_keys=True, default=str, ensure_ascii=False
            ).encode()
        ).hexdigest()
        mutation_key = (
            sha256((actor + ":" + idempotency_key).encode()).hexdigest()
            if idempotency_key
            else None
        )
        try:
            with self.engine.begin() as connection:
                if mutation_key:
                    prior_request = (
                        connection.execute(
                            select(catalog_mutation).where(
                                catalog_mutation.c.mutation_key == mutation_key
                            )
                        )
                        .mappings()
                        .one_or_none()
                    )
                    if prior_request:
                        if prior_request["request_hash"] != fingerprint:
                            raise CatalogError("同一提交编号不能用于不同商品变更。", 409)
                        return prior_request["product_key"]
                revision = advance_revision(connection, current_revision(connection))
                if key:
                    actual_source = connection.execute(
                        select(product.c.source_system).where(product.c.product_key == key)
                    ).scalar_one_or_none()
                    if actual_source and actual_source.startswith("external__"):
                        raise CatalogError("该商品由外部来源维护，请在来源系统修改后同步。", 409)
                    prior = (
                        connection.execute(
                            select(catalog_entry).where(catalog_entry.c.product_key == key)
                        )
                        .mappings()
                        .one_or_none()
                    )
                    if prior is None:
                        raise CatalogError("未找到商品。", 404)
                    if prior["row_version"] != payload.get("row_version"):
                        raise CatalogError("商品已被其他操作更新，请重新打开后编辑。", 409)
                else:
                    if source.startswith("external__"):
                        raise CatalogError(
                            "手工新增请选择工作区来源，外部来源只能通过同步维护。", 403
                        )
                    identifier = payload["product_id"].strip()
                    known_key = connection.execute(
                        select(product.c.product_key)
                        .join(catalog_entry)
                        .where(
                            product.c.source_system == source,
                            product.c.source_product_id == identifier,
                        )
                    ).scalar_one_or_none()
                    if known_key:
                        raise CatalogError("该来源下商品编号已存在，请编辑已有商品。", 409)
                    key = identity(connection, source, identifier, now)
                write_entry(
                    connection,
                    key,
                    values,
                    actor=actor,
                    origin="manual",
                    revision=revision,
                    now=now,
                )
                if mutation_key:
                    connection.execute(
                        catalog_mutation.insert().values(
                            mutation_key=mutation_key,
                            request_hash=fingerprint,
                            product_key=key,
                            created_at=now,
                        )
                    )
        except IntegrityError as error:
            raise CatalogError("商品编号或提交已存在，请刷新后核对结果。", 409) from error
        return key

    def preview(self, payload, source, actor):
        source = validate_source(source)
        items, fields, errors, error_count = parse_catalog_csv(payload)
        counts = {
            "created": 0,
            "updated": 0,
            "unchanged": 0,
            "errors": error_count,
            "total": len(items),
        }
        examples, now = [], datetime.now(UTC)
        with self.engine.begin() as connection:
            revision = current_revision(connection)
            prior_rows = connection.execute(
                select(catalog_entry, product.c.source_product_id)
                .join(product)
                .where(product.c.source_system == source)
            ).mappings()
            priors = {r["source_product_id"]: r for r in prior_rows}
            for item in items:
                prior = priors.get(item["product_id"])
                values = {FIELD_TO_ENTRY[f]: item[f] for f in fields if f in FIELD_TO_ENTRY}
                action = (
                    "created"
                    if prior is None
                    else "updated"
                    if _entry_changes(prior, values)
                    else "unchanged"
                )
                counts[action] += 1
                if len(examples) < 20:
                    examples.append(
                        {
                            "product_id": item["product_id"],
                            "name": item["product_name"],
                            "price": float(item["listed_price"]),
                            "previous_price": float(prior["price"]) if prior else None,
                            "action": action,
                        }
                    )
            preview_id = None
            export_id = "catalog-" + sha256(payload).hexdigest() + "-r" + str(revision)
            if not counts["created"] and not counts["updated"]:
                prior_export = connection.execute(
                    select(import_batch.c.source_export_id)
                    .select_from(import_batch)
                    .join(import_file, import_file.c.batch_id == import_batch.c.batch_id)
                    .join(import_task, import_task.c.batch_id == import_batch.c.batch_id)
                    .where(
                        import_batch.c.schema_version == PRODUCT_CATALOG_SCHEMA,
                        import_batch.c.source_system == source,
                        import_file.c.file_sha256 == sha256(payload).hexdigest(),
                        import_task.c.state == "completed",
                    )
                    .order_by(import_task.c.created_at.desc())
                    .limit(1)
                ).scalar_one_or_none()
                if prior_export:
                    export_id = prior_export
            if not error_count:
                preview_id = str(uuid4())
                connection.execute(
                    catalog_preview.insert().values(
                        preview_id=preview_id,
                        actor_user_id=actor,
                        source_system=source,
                        file_sha256=sha256(payload).hexdigest(),
                        source_export_id=export_id,
                        base_revision=revision,
                        field_names=fields,
                        counts=counts,
                        created_at=now,
                        expires_at=now + timedelta(minutes=15),
                    )
                )
        return {
            "valid": not error_count,
            "dry_run": True,
            "preview_id": preview_id,
            "source_system": source,
            "source_export_id": export_id,
            "counts": counts,
            "items": examples,
            "errors": errors,
            "base_revision": revision,
            "file_results": [
                {
                    "entity_kind": "PRODUCT_MASTER",
                    "sampled_row_count": len(items),
                    "content_truncated": False,
                    "expected_field_count": len(fields),
                    "present_expected_field_count": len(fields),
                    "missing_field_count": 0,
                    "unexpected_field_count": 0,
                    "preview_state": "ready" if not error_count else "rejected",
                }
            ],
            "quality_checks": ["完整文件校验", "商品编号查重", "按编号合并；不删除未包含商品"],
            "publish_checkpoint": "确认后由现有 Worker 完整校验并原子发布。",
        }

    def imports(self, task_id=""):
        with self.engine.connect() as connection:
            q = (
                select(
                    import_task.c.task_id,
                    import_task.c.batch_id,
                    import_task.c.state,
                    import_task.c.created_at,
                    import_task.c.failure_code,
                    import_task.c.dispatch_state,
                    catalog_import_plan.c.counts,
                    catalog_import_plan.c.product_keys,
                )
                .select_from(import_task)
                .join(import_batch, import_task.c.batch_id == import_batch.c.batch_id)
                .outerjoin(
                    catalog_import_plan, catalog_import_plan.c.batch_id == import_batch.c.batch_id
                )
                .where(
                    or_(
                        import_batch.c.schema_version == PRODUCT_CATALOG_SCHEMA,
                        import_batch.c.batch_id.in_(
                            select(catalog_entry.c.origin_batch_id).where(
                                catalog_entry.c.origin_batch_id.is_not(None)
                            )
                        ),
                    )
                )
            )
            if task_id:
                q = q.where(import_task.c.task_id == task_id)
            return [
                {**dict(r), "created_at": _utc(r["created_at"]).isoformat()}
                for r in connection.execute(
                    q.order_by(import_task.c.created_at.desc()).limit(20)
                ).mappings()
            ]

    def inventory_provenance(self):
        with self.engine.connect() as connection:
            sources = set(
                connection.execute(select(product.c.source_system).join(catalog_entry)).scalars()
            )
            inventory_sources = {
                "manual_inventory_csv" if source == DEFAULT_CATALOG_SOURCE else source
                for source in sources
            }
            rows = connection.execute(
                select(data_version.c.source_system, data_version.c.version_key)
                .where(
                    data_version.c.visibility_state == "published",
                    data_version.c.retired_at.is_(None),
                    data_version.c.source_system.in_(inventory_sources),
                    data_version.c.data_version_id.in_(
                        select(inventory_snapshot_fact.c.data_version_id)
                    ),
                )
                .order_by(data_version.c.source_system)
            ).all()
            if not rows:
                return None
            return {
                "source_system": "; ".join(row.source_system for row in rows),
                "data_version_key": "; ".join(row.version_key for row in rows),
            }


def register_import_plan(connection, batch_id, submission, files, actor, now):
    if submission.schema_version != PRODUCT_CATALOG_SCHEMA:
        return
    if len(files) != 1 or files[0].entity_kind != "PRODUCT_MASTER":
        raise CatalogError("商品目录导入只接受一份商品主表。")
    try:
        UUID(str(submission.catalog_preview_id))
    except (ValueError, TypeError, AttributeError) as error:
        raise CatalogError("请先完成商品文件校验，再确认导入。", 409) from error
    p = (
        connection.execute(
            select(catalog_preview).where(
                catalog_preview.c.preview_id == submission.catalog_preview_id
            )
        )
        .mappings()
        .one_or_none()
    )
    if p is None or p["actor_user_id"] != actor or _utc(p["expires_at"]) < _utc(now):
        raise CatalogError("导入预览已失效，请重新校验文件。", 409)
    if (
        p["source_system"] != submission.source_system
        or p["source_export_id"] != submission.source_export_id
        or p["file_sha256"] != files[0].file_sha256
        or p["base_revision"] != current_revision(connection)
    ):
        raise CatalogError("文件、来源或商品目录已变化，请重新校验。", 409)
    connection.execute(
        catalog_import_plan.insert().values(
            batch_id=batch_id,
            preview_id=p["preview_id"],
            base_revision=p["base_revision"],
            field_names=p["field_names"],
            counts=p["counts"],
            product_keys=[],
        )
    )


def publish_catalog(connection, candidate, now):
    """与既有数据发布在同一个事务内更新目录；候选和失败数据从不显示。"""
    if not inspect(connection).has_table("catalog_entry"):
        return  # Old isolated test schemas; a deployed catalogue requires migration 0039.
    batch = (
        connection.execute(
            select(import_batch).where(import_batch.c.batch_id == candidate["origin_batch_id"])
        )
        .mappings()
        .one()
    )
    snapshots = list(
        connection.execute(
            select(product_snapshot).where(
                product_snapshot.c.data_version_id == candidate["data_version_id"]
            )
        ).mappings()
    )
    if not snapshots:
        if connection.execute(
            select(inventory_snapshot_fact.c.inventory_snapshot_fact_id)
            .where(inventory_snapshot_fact.c.data_version_id == candidate["data_version_id"])
            .limit(1)
        ).scalar_one_or_none():
            advance_revision(connection, current_revision(connection))
        return
    plan = (
        connection.execute(
            select(catalog_import_plan).where(catalog_import_plan.c.batch_id == batch["batch_id"])
        )
        .mappings()
        .one_or_none()
    )
    base = current_revision(connection)
    if plan and plan["base_revision"] != base:
        raise CatalogError("商品目录已更新，请重新校验并提交导入。", 409)
    revision = advance_revision(connection, base)
    created = updated = unchanged = 0
    keys = []
    for snapshot in snapshots:
        fields = {
            "name": snapshot["product_name"],
            "category_name": snapshot["category_name"],
            "price": snapshot["listed_price"],
            "status": snapshot["product_status"],
            "department_name": snapshot["department_name"],
            "description": snapshot["description"],
        }
        prior = (
            connection.execute(
                select(catalog_entry).where(catalog_entry.c.product_key == snapshot["product_key"])
            )
            .mappings()
            .one_or_none()
        )
        if plan:
            provided = {FIELD_TO_ENTRY[f] for f in plan["field_names"] if f in FIELD_TO_ENTRY}
            # Description is loaded from the original CSV separately, never invented in snapshots.
            fields = {k: v for k, v in fields.items() if k in provided or prior is None}
        elif prior:
            fields.pop("description")
            if prior["origin"] == "manual" and _entry_changes(prior, fields):
                raise CatalogError("导入与人工编辑冲突，请从商品页预览并确认更新。", 409)
        result = write_entry(
            connection,
            snapshot["product_key"],
            fields,
            actor=batch["submitted_by_user_id"],
            origin="external" if batch["source_system"].startswith("external__") else "import",
            revision=revision,
            now=now,
            batch_id=batch["batch_id"],
        )
        created += result == "created"
        updated += result == "updated"
        unchanged += result == "unchanged"
        if result != "unchanged":
            keys.append(snapshot["product_key"])
    if plan:
        connection.execute(
            update(catalog_import_plan)
            .where(catalog_import_plan.c.batch_id == batch["batch_id"])
            .values(
                counts={
                    "created": created,
                    "updated": updated,
                    "unchanged": unchanged,
                    "errors": 0,
                    "total": len(snapshots),
                },
                product_keys=keys,
            )
        )
