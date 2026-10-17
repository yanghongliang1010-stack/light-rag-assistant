"""商品写入的字段、金额和并发合同。"""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.catalog_csv import DEFAULT_CATALOG_SOURCE


class CatalogFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=256)
    price: Decimal = Field(
        ge=0, lt=Decimal("100000000000000"), max_digits=18, decimal_places=4, allow_inf_nan=False
    )
    category_name: str = Field(default="未分类", max_length=128)
    status: str = Field(default="在售", min_length=1, max_length=64)
    department_name: str = Field(default="未分配", max_length=128)
    description: str = Field(default="", max_length=2000)

    @field_validator("name", "category_name", "status", "department_name")
    @classmethod
    def no_controls(cls, value):
        if any(ord(c) < 32 for c in value):
            raise ValueError("字段不能包含控制字符")
        return value


class CreateCatalogProduct(CatalogFields):
    product_id: str = Field(min_length=1, max_length=128)
    source_system: str = Field(default=DEFAULT_CATALOG_SOURCE, min_length=1, max_length=64)

    @field_validator("product_id", "source_system")
    @classmethod
    def valid_identifier(cls, value):
        if any(ord(c) < 32 for c in value):
            raise ValueError("编号不能包含控制字符")
        return value


class EditCatalogProduct(CatalogFields):
    row_version: int = Field(ge=1)
