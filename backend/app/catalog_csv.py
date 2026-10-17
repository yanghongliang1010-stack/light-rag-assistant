"""商品 CSV 的统一表头映射和完整校验；预览与 Worker 共用。"""

import csv
from decimal import Decimal, InvalidOperation
from io import StringIO

PRODUCT_CATALOG_SCHEMA = "qa-core-product-catalog-v1"
DEFAULT_CATALOG_SOURCE = "manual_retail_csv"
MAX_CATALOG_BYTES = 100 * 1024 * 1024
MAX_CATALOG_ROWS = 100_000
ALIASES = {
    "商品编号": "product_id",
    "商品名称": "product_name",
    "名称": "product_name",
    "类别": "category_name",
    "分类": "category_name",
    "售价": "listed_price",
    "价格": "listed_price",
    "商品状态": "product_status",
    "状态": "product_status",
    "部门": "department_name",
    "描述": "description",
    **{
        key: key
        for key in (
            "product_id",
            "product_name",
            "category_name",
            "listed_price",
            "product_status",
            "department_name",
            "description",
        )
    },
}
FIELD_LABELS = {
    "product_id": "商品编号",
    "product_name": "商品名称",
    "listed_price": "售价",
    "category_name": "类别",
    "product_status": "商品状态",
    "department_name": "部门",
    "description": "描述",
}
FIELD_TO_ENTRY = {
    "product_name": "name",
    "listed_price": "price",
    "category_name": "category_name",
    "product_status": "status",
    "department_name": "department_name",
    "description": "description",
}
DEFAULTS = {
    "category_name": "未分类",
    "product_status": "在售",
    "department_name": "未分配",
    "description": "",
}


class CatalogError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def parse_catalog_csv(payload):
    if not payload or len(payload) > MAX_CATALOG_BYTES:
        raise CatalogError("请选择非空 CSV，单文件不能超过 100 MiB。")
    try:
        rows = csv.reader(StringIO(payload.decode("utf-8-sig")), strict=True)
        raw_headers = next(rows)
        headers = [ALIASES.get(h.strip()) for h in raw_headers]
        if not headers or any(h is None for h in headers):
            raise CatalogError("存在未识别字段，请使用商品模板；只保留商品资料字段。")
        if len(headers) != len(set(headers)):
            raise CatalogError("表头存在重复字段，请修正后上传。")
        if not {"product_id", "product_name", "listed_price"} <= set(headers):
            raise CatalogError("缺少必填字段：商品编号、商品名称、售价。")
        items, errors, error_count, seen = [], [], 0, set()
        for line, row in enumerate(rows, 2):
            if not any(cell.strip() for cell in row):
                continue
            if len(items) >= MAX_CATALOG_ROWS:
                raise CatalogError("单次导入最多 100,000 个商品，请拆分文件。")
            item = dict(DEFAULTS)
            item.update(dict(zip(headers, [cell.strip() for cell in row])))
            issues = []
            if len(row) != len(headers):
                issues.append(("文件列数", "字段数量与表头不一致。"))
            for field, limit in [
                ("product_id", 128),
                ("product_name", 256),
                ("category_name", 128),
                ("product_status", 64),
                ("department_name", 128),
                ("description", 2000),
            ]:
                value = item.get(field, "")
                if (
                    (field in ("product_id", "product_name") and not value)
                    or len(value) > limit
                    or any(
                        ord(c) < 32 and not (field == "description" and c in "\n\r\t")
                        for c in value
                    )
                ):
                    issues.append((FIELD_LABELS[field], "内容为空、过长或包含控制字符，请修正。"))
            if item.get("product_id") in seen:
                issues.append(("商品编号", "文件内商品编号重复。"))
            seen.add(item.get("product_id"))
            try:
                price = Decimal(item.get("listed_price", ""))
                if (
                    not price.is_finite()
                    or price < 0
                    or price >= Decimal("100000000000000")
                    or price.as_tuple().exponent < -4
                ):
                    raise InvalidOperation
                item["listed_price"] = price
            except (InvalidOperation, ValueError):
                issues.append(("售价", "请填写非负价格，最多四位小数。"))
                item["listed_price"] = Decimal("0")
            for field, message in issues:
                error_count += 1
                if len(errors) < 50:
                    errors.append({"row": line, "field": field, "message": message})
            items.append(item)
        if not items:
            raise CatalogError("文件没有商品记录。")
        return items, headers, errors, error_count
    except (UnicodeError, csv.Error, StopIteration) as error:
        raise CatalogError("请使用格式完整的 UTF-8 CSV 文件。") from error


def worker_product_rows(payload):
    items, headers, errors, count = parse_catalog_csv(payload)
    if count:
        raise CatalogError("商品文件未通过完整字段校验。")
    return [
        {
            "source_product_id": p["product_id"],
            "product_name": p["product_name"],
            "listed_price": p["listed_price"],
            "category_name": p["category_name"],
            "product_status": p["product_status"],
            "department_name": p["department_name"],
            "description": p["description"],
        }
        for p in items
    ]
