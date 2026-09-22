# =============================================================================
# QA Core 模块说明：backend/scripts/prepare_uci_daily_snapshots.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Prepare privacy-minimized daily CSV snapshots from UCI Online Retail II.

This utility is intentionally kept outside the application runtime path.  It
reads the source workbook from a private directory and writes only the
application import columns to a private processed directory.  Customer IDs are
never copied to output files.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

PRODUCT_FIELDS = (
    "product_id",
    "product_name",
    "category_name",
    "listed_price",
    "product_status",
    "department_name",
)
ORDER_FIELDS = (
    "order_detail_id",
    "order_id",
    "product_id",
    "ordered_at",
    "order_status",
    "item_quantity",
    "original_unit_price",
    "gross_sales_amount",
    "discount_amount",
    "recorded_sales_amount",
    "recorded_profit_amount",
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--days", type=int, default=10)
    args = parser.parse_args()
    if args.days < 1:
        raise SystemExit("--days must be positive")

    source = args.source.resolve()
    output = args.output.resolve()
    if not source.is_file() or source.suffix.lower() != ".xlsx":
        raise SystemExit("source workbook is missing or not an .xlsx file")
    output.mkdir(parents=True, exist_ok=True)
    os.chmod(output, 0o700)

    records_by_day: dict[str, list[dict[str, str]]] = defaultdict(list)
    selected_days: list[str] = []
    workbook = load_workbook(source, read_only=True, data_only=True)
    finished = False
    for sheet in workbook.worksheets:
        rows = sheet.iter_rows(values_only=True)
        headers = [str(value) if value is not None else "" for value in next(rows)]
        required = {"Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price"}
        if set(headers) != required | {"Customer ID", "Country"}:
            raise SystemExit("UCI workbook headers do not match the confirmed source contract")
        for row_number, values in enumerate(rows, start=2):
            raw = dict(zip(headers, values))
            ordered_at = raw["InvoiceDate"]
            if not isinstance(ordered_at, datetime):
                continue
            business_day = ordered_at.date().isoformat()
            if business_day not in selected_days:
                if len(selected_days) >= args.days:
                    finished = True
                    break
                selected_days.append(business_day)
            if business_day not in selected_days:
                continue
            product_id = str(raw["StockCode"] or "").strip()
            product_name = str(raw["Description"] or "").strip()
            invoice = str(raw["Invoice"] or "").strip()
            quantity = raw["Quantity"]
            price = raw["Price"]
            if (
                not product_id
                or not product_name
                or not invoice
                or quantity in (None, 0)
                or price is None
            ):
                continue
            quantity_value = abs(int(quantity))
            price_value = float(price)
            gross = quantity_value * price_value
            records_by_day[business_day].append(
                {
                    "order_detail_id": f"uci-ii-{sheet.title.replace(' ', '-')}-{row_number}",
                    "order_id": invoice,
                    "product_id": product_id,
                    "ordered_at": ordered_at.strftime("%Y-%m-%d %H:%M:%S"),
                    "order_status": "已关闭" if invoice.upper().startswith("C") else "已完成",
                    "item_quantity": str(quantity_value),
                    "original_unit_price": f"{price_value:.4f}",
                    "gross_sales_amount": f"{gross:.4f}",
                    "discount_amount": "0.0000",
                    "recorded_sales_amount": f"{gross:.4f}",
                    "recorded_profit_amount": "0.0000",
                    "_product_name": product_name,
                }
            )
        if finished:
            break

    if len(selected_days) != args.days or any(not records_by_day[day] for day in selected_days):
        raise SystemExit("source does not contain enough complete non-empty business days")
    for day in selected_days:
        day_dir = output / day
        day_dir.mkdir(mode=0o700, exist_ok=False)
        orders = records_by_day[day]
        products: dict[str, dict[str, str]] = {}
        for record in orders:
            product_id = record["product_id"]
            products[product_id] = {
                "product_id": product_id,
                "product_name": record.pop("_product_name"),
                "category_name": "General Merchandise",
                "listed_price": record["original_unit_price"],
                "product_status": "在售",
                "department_name": "Online Retail",
            }
        product_path = day_dir / "product_master.csv"
        order_path = day_dir / "order_detail.csv"
        _write_csv(product_path, PRODUCT_FIELDS, products.values())
        _write_csv(order_path, ORDER_FIELDS, orders)
        manifest = {
            "batch_type": "DAILY_PARTITION_SNAPSHOT",
            "source_system": "uci_online_retail_ii",
            "source_export_id": f"uci-online-retail-ii-{day}",
            "source_exported_at": "2019-09-20T00:00:00+00:00",
            "schema_version": "qa-core-public-example-v1",
            "timezone": "Europe/London",
            "currency": "GBP",
            "business_date_start": day,
            "business_date_end": day,
            "complete_snapshot": True,
            "authorization_scope": "UCI Online Retail II CC BY 4.0; local QA Core pilot",
            "files": {
                "product_master": _file_metadata(product_path),
                "order_detail": _file_metadata(order_path),
            },
        }
        manifest_path = day_dir / "batch_manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        os.chmod(manifest_path, 0o600)
    print(json.dumps({"prepared_business_dates": selected_days, "batch_count": len(selected_days)}))


def _write_csv(path: Path, fields: tuple[str, ...], rows: object) -> None:
    with path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    os.chmod(path, 0o600)


def _file_metadata(path: Path) -> dict[str, object]:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    with path.open("r", encoding="utf-8", newline="") as handle:
        row_count = sum(1 for _ in csv.reader(handle)) - 1
    return {"filename": path.name, "row_count": row_count, "sha256": digest}


if __name__ == "__main__":
    main()
