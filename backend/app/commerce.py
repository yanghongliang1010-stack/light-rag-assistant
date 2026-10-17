# =============================================================================
# QA Core 模块说明：backend/app/commerce.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""从本地商品目录和订单 JSON 读取只读查询数据。"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

EXTERNAL_DUMMYJSON_CATALOG = "external_catalog_dummyjson_v1"
_SUPPORTED_CATALOG_SOURCES = {"bundled", EXTERNAL_DUMMYJSON_CATALOG}
_CATALOG_SOURCE_LABELS = {
    "bundled": "内置商品目录 v1",
    EXTERNAL_DUMMYJSON_CATALOG: "外部商品目录（版本 v1）",
}


class CatalogSourceError(ValueError):
    """目录来源不满足已登记的字段合同。"""


@dataclass(frozen=True)
class Product:
    product_id: str
    name: str
    price: float
    stock: int | None
    status: str
    description: str


@dataclass(frozen=True)
class Order:
    order_id: str
    product_id: str
    product_name: str
    amount: float
    status: str
    logistics: str


class CommerceStore:
    """低配置电脑可直接运行的只读商品目录与订单适配器。"""

    def __init__(self, data_dir: Path, *, catalog_source: str = "bundled") -> None:
        normalized_source = catalog_source.strip().lower() or "bundled"
        if normalized_source not in _SUPPORTED_CATALOG_SOURCES:
            raise CatalogSourceError("不支持的商品目录来源配置。")
        self.catalog_source = normalized_source
        self.products = self._load_products(data_dir, normalized_source)
        self.orders = [Order(**item) for item in self._read(data_dir / "orders.json")]

    @property
    def catalog_source_label(self) -> str:
        return _CATALOG_SOURCE_LABELS[self.catalog_source]

    @classmethod
    def _load_products(cls, data_dir: Path, catalog_source: str) -> list[Product]:
        if catalog_source == "bundled":
            return [Product(**item) for item in cls._read(data_dir / "products.json")]
        return cls._read_external_dummyjson_catalog(
            data_dir / "external" / "dummyjson_products.json"
        )

    @staticmethod
    def _read(path: Path) -> list[dict[str, object]]:
        if not path.exists():
            return []
        records = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(records, list):
            raise ValueError(f"示例数据格式错误：{path.name} 的根节点必须是数组")
        return records

    @staticmethod
    def _read_external_dummyjson_catalog(path: Path) -> list[Product]:
        if not path.exists():
            raise CatalogSourceError("商品目录文件未找到。")
        try:
            payload: Any = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise CatalogSourceError("商品目录文件无法读取。") from error
        records = payload.get("products") if isinstance(payload, dict) else None
        if not isinstance(records, list) or not records:
            raise CatalogSourceError("商品目录缺少 products 数组。")

        products: list[Product] = []
        source_ids: set[str] = set()
        for raw in records:
            if not isinstance(raw, dict):
                raise CatalogSourceError("商品目录包含无效商品记录。")
            source_id = CommerceStore._required_text(raw, "id")
            if source_id in source_ids:
                raise CatalogSourceError("商品目录存在重复商品编号。")
            source_ids.add(source_id)
            products.append(
                Product(
                    product_id=f"DUMMY-{source_id}",
                    name=CommerceStore._required_text(raw, "title"),
                    price=CommerceStore._non_negative_number(raw, "price"),
                    stock=CommerceStore._non_negative_integer(raw, "stock"),
                    status=CommerceStore._required_text(raw, "availabilityStatus"),
                    description=CommerceStore._required_text(raw, "description"),
                )
            )
        return products

    @staticmethod
    def _required_text(raw: dict[str, object], field: str) -> str:
        value = raw.get(field)
        text = str(value).strip() if value is not None else ""
        if not text:
            raise CatalogSourceError("商品目录缺少必填字段。")
        return text

    @staticmethod
    def _non_negative_number(raw: dict[str, object], field: str) -> float:
        value = raw.get(field)
        if isinstance(value, bool):
            raise CatalogSourceError("商品目录金额字段无效。")
        try:
            parsed = float(value)
        except (TypeError, ValueError) as error:
            raise CatalogSourceError("商品目录金额字段无效。") from error
        if not math.isfinite(parsed) or parsed < 0:
            raise CatalogSourceError("商品目录金额字段无效。")
        return parsed

    @staticmethod
    def _non_negative_integer(raw: dict[str, object], field: str) -> int:
        value = raw.get(field)
        if isinstance(value, bool):
            raise CatalogSourceError("商品目录库存字段无效。")
        try:
            parsed = int(value)
        except (TypeError, ValueError) as error:
            raise CatalogSourceError("商品目录库存字段无效。") from error
        if parsed < 0 or str(parsed) != str(value).strip():
            raise CatalogSourceError("商品目录库存字段无效。")
        return parsed

    def list_products(self) -> list[Product]:
        return list(self.products)

    def get_product(self, product_id: str) -> Product | None:
        normalized = product_id.strip().upper()
        return next((item for item in self.products if item.product_id.upper() == normalized), None)

    def search_products(self, query: str) -> list[Product]:
        normalized = query.strip().lower()
        if not normalized:
            return self.list_products()
        exact_id = self.get_product(normalized)
        if exact_id:
            return [exact_id]
        return [
            item
            for item in self.products
            if item.name.lower() in normalized
            or normalized in item.name.lower()
            or item.product_id.lower() in normalized
            or any(token and token in normalized for token in _name_tokens(item.name))
        ]

    def get_order(self, order_id: str) -> Order | None:
        normalized = order_id.strip().upper().replace("_", "-")
        return next((item for item in self.orders if item.order_id.upper() == normalized), None)


def _name_tokens(name: str) -> list[str]:
    """为演示数据生成少量稳定关键词，不依赖中文分词库。"""
    tokens = [name]
    for marker in ("轻羽", "耳机", "云朵", "保温杯", "星轨", "键盘"):
        if marker in name:
            tokens.append(marker)
    return tokens


def catalog_source_from_environment() -> str:
    """读取受限枚举配置，不接受任意文件路径。"""
    return os.getenv("QA_CORE_CATALOG_SOURCE", "bundled").strip().lower() or "bundled"
