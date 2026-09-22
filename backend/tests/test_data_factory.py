# =============================================================================
# QA Core 模块说明：backend/tests/test_data_factory.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import json
import tempfile
import unittest
from pathlib import Path

from tests.factories import (
    PUBLIC_SYNTHETIC_DATASET_ID,
    SYNTHETIC_ORDERS,
    SYNTHETIC_PRODUCTS,
    synthetic_document,
    write_commerce_fixture,
)


class TestDataFactoryTests(unittest.TestCase):
    def test_factory_writes_only_deterministic_public_synthetic_records(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = write_commerce_fixture(Path(directory))
            products = json.loads((root / "products.json").read_text(encoding="utf-8"))
            orders = json.loads((root / "orders.json").read_text(encoding="utf-8"))

        self.assertEqual(products, list(SYNTHETIC_PRODUCTS))
        self.assertEqual(orders, list(SYNTHETIC_ORDERS))
        self.assertEqual(PUBLIC_SYNTHETIC_DATASET_ID, "qa-core-public-synthetic-v1")

    def test_document_factory_returns_public_bytes_without_file_access(self) -> None:
        filename, content = synthetic_document()

        self.assertEqual(filename, "rag-guide.txt")
        self.assertIn("RAG", content.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
