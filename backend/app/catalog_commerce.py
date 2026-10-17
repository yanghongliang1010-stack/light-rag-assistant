"""为原有问答工具与办公导出适配同一商品目录，订单查询沿用已有来源。"""

from app.catalog_csv import CatalogError
from app.commerce import Product


class CatalogCommerce:
    def __init__(self, legacy, provider, enabled):
        self.legacy = legacy
        self.provider = provider
        self.enabled = enabled

    @property
    def catalog_source(self):
        return "database" if self.enabled() else self.legacy.catalog_source

    @property
    def catalog_source_label(self):
        return (
            f"已发布商品目录 · 目录版本 {self.provider().revision()}"
            if self.enabled()
            else self.legacy.catalog_source_label
        )

    @property
    def products(self):
        return self.list_products()

    @property
    def orders(self):
        return self.legacy.orders

    @property
    def inventory_provenance(self):
        return self.provider().inventory_provenance() if self.enabled() else None

    @staticmethod
    def _product(row):
        return Product(
            **{
                field: row[field]
                for field in ("product_id", "name", "price", "stock", "status", "description")
            }
        )

    def list_products(self):
        return (
            [self._product(r) for r in self.provider().list()]
            if self.enabled()
            else self.legacy.list_products()
        )

    def search_products(self, query):
        return (
            [self._product(r) for r in self.provider().list(query)]
            if self.enabled()
            else self.legacy.search_products(query)
        )

    def get_product(self, identifier):
        if not self.enabled():
            return self.legacy.get_product(identifier)
        try:
            return self._product(self.provider().get(identifier))
        except CatalogError as error:
            if error.status in (404, 409):
                return None
            raise

    def get_order(self, identifier):
        return self.legacy.get_order(identifier)
