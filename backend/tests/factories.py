# =============================================================================
# QA Core 模块说明：backend/tests/factories.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""公开合成测试数据工厂；不得读取、复制或派生真实业务数据。"""

from __future__ import annotations

import json
from pathlib import Path

PUBLIC_SYNTHETIC_DATASET_ID = "qa-core-public-synthetic-v1"

SYNTHETIC_PRODUCTS = (
    {
        "product_id": "P1001",
        "name": "轻羽降噪耳机",
        "price": 399.0,
        "stock": 28,
        "status": "在售",
        "description": "公开合成测试商品，不对应真实业务。",
    },
    {
        "product_id": "P1002",
        "name": "云朵保温杯",
        "price": 89.0,
        "stock": 0,
        "status": "缺货",
        "description": "公开合成测试商品，不对应真实业务。",
    },
)

SYNTHETIC_ORDERS = (
    {
        "order_id": "ORD-10001",
        "product_id": "P1001",
        "product_name": "轻羽降噪耳机",
        "amount": 399.0,
        "status": "运输中",
        "logistics": "杭州中转",
    },
)

SYNTHETIC_RAG_DOCUMENT = "RAG 会先检索资料，再根据资料回答问题。知识库回答必须返回来源。"


def write_commerce_fixture(root: Path) -> Path:
    """在调用方提供的临时目录写入确定性的公开模拟商品和订单。"""
    root.mkdir(parents=True, exist_ok=True)
    _write_json(root / "products.json", SYNTHETIC_PRODUCTS)
    _write_json(root / "orders.json", SYNTHETIC_ORDERS)
    return root


def synthetic_document(*, filename: str = "rag-guide.txt") -> tuple[str, bytes]:
    """返回固定的公开合成 RAG 文档，不访问文件系统。"""
    return filename, SYNTHETIC_RAG_DOCUMENT.encode("utf-8")


def _write_json(path: Path, records: tuple[dict[str, object], ...]) -> None:
    path.write_text(
        json.dumps(records, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
