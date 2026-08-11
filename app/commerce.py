"""从本地 JSON 读取模拟商品和订单，只提供查询，不提供写操作。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Product:
    product_id: str
    name: str
    price: float
    stock: int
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
    """低配置电脑可直接运行的只读业务数据适配器。"""

    def __init__(self, data_dir: Path) -> None:
        self.products = [Product(**item) for item in self._read(data_dir / "products.json")]
        self.orders = [Order(**item) for item in self._read(data_dir / "orders.json")]

    @staticmethod
    def _read(path: Path) -> list[dict[str, object]]:
        if not path.exists():
            return []
        records = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(records, list):
            raise ValueError(f"示例数据格式错误：{path.name} 的根节点必须是数组")
        return records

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
