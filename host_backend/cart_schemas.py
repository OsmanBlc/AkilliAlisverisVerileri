from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AddCartItemRequest(BaseModel):
    sku: str = Field(min_length=1, max_length=40)
    quantity: int = Field(ge=1, le=100)


class CheckoutCartItemRequest(BaseModel):
    sku: str = Field(min_length=1, max_length=40)
    quantity: int = Field(ge=1, le=100)
    expected_unit_price: Decimal = Field(ge=0)


class CheckoutCartRequest(BaseModel):
    checkout_id: UUID
    items: list[CheckoutCartItemRequest] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def require_unique_products(self) -> "CheckoutCartRequest":
        skus = [item.sku for item in self.items]
        if len(skus) != len(set(skus)):
            raise ValueError("Sepette aynı ürün birden fazla kez bulunamaz.")
        return self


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
