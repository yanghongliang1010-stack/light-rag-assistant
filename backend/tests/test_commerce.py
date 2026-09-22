# =============================================================================
# QA Core 模块说明：backend/tests/test_commerce.py
# 模块职责：验证 QA Core 对应能力的正常路径、异常路径与安全边界。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
import json
import tempfile
import unittest
from pathlib import Path

from app.commerce import CatalogSourceError, CommerceStore
from tests.factories import write_commerce_fixture


class CommerceStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        root = write_commerce_fixture(Path(self.directory.name))
        self.store = CommerceStore(root)

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_get_product_by_id_is_case_insensitive(self) -> None:
        self.assertEqual(self.store.get_product("p1001").name, "轻羽降噪耳机")

    def test_search_product_by_name_in_question(self) -> None:
        results = self.store.search_products("轻羽降噪耳机多少钱")
        self.assertEqual([item.product_id for item in results], ["P1001"])

    def test_search_product_by_keyword(self) -> None:
        self.assertEqual(self.store.search_products("耳机库存")[0].product_id, "P1001")

    def test_blank_search_lists_all_products(self) -> None:
        self.assertEqual(len(self.store.search_products("")), 2)

    def test_unknown_product_returns_none(self) -> None:
        self.assertIsNone(self.store.get_product("P9999"))

    def test_get_order_normalizes_separator(self) -> None:
        self.assertEqual(self.store.get_order("ord_10001").status, "运输中")

    def test_store_exposes_no_write_operation(self) -> None:
        self.assertFalse(hasattr(self.store, "update_order"))

    def test_external_catalog_maps_registered_product_fields(self) -> None:
        external = Path(self.directory.name) / "external"
        external.mkdir()
        (external / "dummyjson_products.json").write_text(
            json.dumps(
                {
                    "products": [
                        {
                            "id": 7,
                            "title": "Catalog Product",
                            "price": 19.5,
                            "stock": 4,
                            "availabilityStatus": "In Stock",
                            "description": "Catalog description",
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        store = CommerceStore(
            Path(self.directory.name), catalog_source="external_catalog_dummyjson_v1"
        )
        product = store.get_product("dummy-7")
        self.assertIsNotNone(product)
        self.assertEqual(product.name, "Catalog Product")
        self.assertEqual(product.stock, 4)
        self.assertEqual(store.catalog_source, "external_catalog_dummyjson_v1")
        self.assertEqual(store.catalog_source_label, "外部商品目录（版本 v1）")

    def test_external_catalog_rejects_duplicate_source_ids(self) -> None:
        external = Path(self.directory.name) / "external"
        external.mkdir()
        product = {
            "id": 7,
            "title": "Catalog Product",
            "price": 19.5,
            "stock": 4,
            "availabilityStatus": "In Stock",
            "description": "Catalog description",
        }
        (external / "dummyjson_products.json").write_text(
            json.dumps({"products": [product, product]}), encoding="utf-8"
        )
        with self.assertRaisesRegex(CatalogSourceError, "重复商品编号"):
            CommerceStore(Path(self.directory.name), catalog_source="external_catalog_dummyjson_v1")

    def test_external_catalog_rejects_invalid_stock(self) -> None:
        external = Path(self.directory.name) / "external"
        external.mkdir()
        (external / "dummyjson_products.json").write_text(
            json.dumps(
                {
                    "products": [
                        {
                            "id": 7,
                            "title": "Catalog Product",
                            "price": 19.5,
                            "stock": -1,
                            "availabilityStatus": "In Stock",
                            "description": "Catalog description",
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(CatalogSourceError, "库存字段无效"):
            CommerceStore(Path(self.directory.name), catalog_source="external_catalog_dummyjson_v1")


if __name__ == "__main__":
    unittest.main()
