import tempfile
import unittest
from pathlib import Path

from app.commerce import CommerceStore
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


if __name__ == "__main__":
    unittest.main()
