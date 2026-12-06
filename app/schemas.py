from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class BrandRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class CategoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    parent_id: int | None


class LabelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class PriceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    amount: Decimal
    currency: str
    recorded_at: datetime


class StockRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    quantity: int
    recorded_at: datetime


class ProductRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sku: str
    name: str
    unit: str
    data_source: str
    brand: BrandRead
    category: CategoryRead
    allergens: list[LabelRead]
    diet_labels: list[LabelRead]
    price: PriceRead | None = None
    stock: StockRead | None = None
