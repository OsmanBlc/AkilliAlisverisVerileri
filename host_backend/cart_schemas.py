from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AddCartItemRequest(BaseModel):
    sku: str = Field(min_length=1, max_length=40)
    quantity: int = Field(ge=1, le=100)


class CartItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    sku: str
    name: str
    quantity: int
    unit_price: Decimal
    current_price: Decimal | None
    stock: int | None
    subtotal: Decimal
    price_changed: bool


class CartRead(BaseModel):
    id: UUID
    status: str
    items: list[CartItemRead]
    total: Decimal
    price_changed: bool
