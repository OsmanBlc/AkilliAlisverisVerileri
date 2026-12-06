from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_session
from app.models import HostCart, HostCartItem, Price, Product, Stock
from host_backend.cart_schemas import (
    AddCartItemRequest,
    CartItemRead,
    CartRead,
    CheckoutCartRequest,
)

router = APIRouter(prefix="/api/v1/carts", tags=["host carts"])


def get_cart(session: Session, cart_id: UUID, *, lock: bool = False) -> HostCart:
    statement = (
        select(HostCart)
        .where(HostCart.id == cart_id)
        .options(selectinload(HostCart.items).selectinload(HostCartItem.product))
    )
    if lock:
        statement = statement.with_for_update()
    cart = session.scalar(statement)
    if cart is None:
        raise HTTPException(status_code=404, detail="Sepet bulunamadı.")
    return cart


def latest_price(session: Session, product_id: int, *, lock: bool = False) -> Price | None:
    statement = (
        select(Price)
        .where(Price.product_id == product_id)
        .order_by(Price.recorded_at.desc(), Price.id.desc())
        .limit(1)
    )
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def latest_stock(session: Session, product_id: int, *, lock: bool = False) -> Stock | None:
    statement = (
        select(Stock)
        .where(Stock.product_id == product_id)
        .order_by(Stock.recorded_at.desc(), Stock.id.desc())
        .limit(1)
    )
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def cart_response(session: Session, cart: HostCart) -> CartRead:
    product_ids = [item.product_id for item in cart.items]
    latest_prices = {}
    latest_stocks = {}
    if product_ids:
        for price in session.scalars(
            select(Price)
            .where(Price.product_id.in_(product_ids))
            .order_by(Price.product_id, Price.recorded_at.desc(), Price.id.desc())
        ):
            latest_prices.setdefault(price.product_id, price)
        for stock in session.scalars(
            select(Stock)
            .where(Stock.product_id.in_(product_ids))
            .order_by(Stock.product_id, Stock.recorded_at.desc(), Stock.id.desc())
        ):
            latest_stocks.setdefault(stock.product_id, stock)

    items = []
    for item in cart.items:
        price = latest_prices.get(item.product_id)
        stock = latest_stocks.get(item.product_id)
        current_price = price.amount if price is not None else None
        changed = current_price != item.unit_price
        items.append(
            CartItemRead(
                sku=item.product.sku,
                name=item.product.name,
                quantity=item.quantity,
                unit_price=item.unit_price,
                current_price=current_price,
                stock=stock.quantity if stock is not None else None,
                subtotal=item.unit_price * item.quantity,
                price_changed=changed,
            )
        )
    return CartRead(
        id=cart.id,
        status=cart.status,
        items=items,
        total=sum((item.subtotal for item in items), Decimal("0.00")),
        price_changed=any(item.price_changed for item in items),
    )


def require_active_cart(cart: HostCart) -> None:
    if cart.status != "active":
        raise HTTPException(status_code=409, detail="Onaylanmış sepet değiştirilemez.")


def confirm_cart_in_transaction(session: Session, cart: HostCart) -> CartRead:
    require_active_cart(cart)
    if not cart.items:
        raise HTTPException(status_code=409, detail="Boş sepet onaylanamaz.")

    product_ids = sorted(item.product_id for item in cart.items)
    locked_products = session.scalars(
        select(Product)
        .where(Product.id.in_(product_ids))
        .order_by(Product.id)
        .with_for_update()
    ).all()
    products_by_id = {product.id: product for product in locked_products}
    current_stocks = {}
    changes = []

    for item in cart.items:
        product = products_by_id.get(item.product_id)
        if product is None:
            raise HTTPException(status_code=409, detail="Sepetteki ürün artık mevcut değil.")
        price = latest_price(session, product.id, lock=True)
        stock = latest_stock(session, product.id, lock=True)
        if price is None or stock is None:
            raise HTTPException(
                status_code=409,
                detail=f"{product.sku} için fiyat veya stok bilgisi bulunamadı.",
            )
        current_stocks[product.id] = stock
        if price.amount != item.unit_price:
            changes.append(
                {
                    "sku": product.sku,
                    "cart_price": str(item.unit_price),
                    "current_price": str(price.amount),
                }
            )
        if stock.quantity < item.quantity:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Sepetteki miktar mevcut stoğu aşıyor.",
                    "sku": product.sku,
                    "available": stock.quantity,
                    "requested": item.quantity,
                },
            )

    if changes:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Sepetteki ürün fiyatları değişti; lütfen sepeti kontrol edin.",
                "price_changes": changes,
            },
        )

    for item in cart.items:
        stock = current_stocks[item.product_id]
        session.add(
            Stock(
                product_id=item.product_id,
                quantity=stock.quantity - item.quantity,
                recorded_at=datetime.now(timezone.utc),
            )
        )
    cart.status = "confirmed"
    cart.updated_at = datetime.now(timezone.utc)
    session.flush()
    return cart_response(session, cart)


@router.post("", response_model=CartRead, status_code=status.HTTP_201_CREATED)
def create_cart(session: Session = Depends(get_session)) -> CartRead:
    with session.begin():
        cart = HostCart()
        session.add(cart)
        session.flush()
        result = cart_response(session, cart)
    return result


@router.post("/checkout", response_model=CartRead)
def checkout_cart(
    checkout: CheckoutCartRequest,
    session: Session = Depends(get_session),
) -> CartRead:
    with session.begin():
        existing_cart = session.scalar(
            select(HostCart)
            .where(HostCart.id == checkout.checkout_id)
            .with_for_update()
        )
        if existing_cart is not None:
            cart = get_cart(session, checkout.checkout_id)
            existing_items = {
                item.sku: (item.quantity, item.unit_price) for item in cart.items
            }
            requested_items = {
                item.sku: (item.quantity, item.expected_unit_price)
                for item in checkout.items
            }
            if cart.status != "confirmed" or existing_items != requested_items:
                raise HTTPException(
                    status_code=409,
                    detail="Bu onay anahtarı farklı veya tamamlanmamış bir sepette kullanılmış.",
                )
            result = cart_response(session, cart)
        else:
            products = session.scalars(
                select(Product)
                .where(Product.sku.in_([item.sku for item in checkout.items]))
                .order_by(Product.id)
                .with_for_update()
            ).all()
            products_by_sku = {product.sku: product for product in products}
            cart = HostCart(id=checkout.checkout_id)
            session.add(cart)
            session.flush()

            for requested_item in checkout.items:
                product = products_by_sku.get(requested_item.sku)
                if product is None:
                    raise HTTPException(
                        status_code=404,
                        detail=f"{requested_item.sku} kodlu ürün bulunamadı.",
                    )
                price = latest_price(session, product.id, lock=True)
                stock = latest_stock(session, product.id, lock=True)
                if price is None or stock is None:
                    raise HTTPException(
                        status_code=409,
                        detail=f"{product.sku} için fiyat veya stok bilgisi bulunamadı.",
                    )
                if price.amount != requested_item.expected_unit_price:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "message": "Sepetteki ürünün fiyatı değişti; lütfen sepeti kontrol edin.",
                            "sku": product.sku,
                            "expected_price": str(requested_item.expected_unit_price),
                            "current_price": str(price.amount),
                        },
                    )
                if stock.quantity < requested_item.quantity:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "message": "Sepetteki miktar mevcut stoğu aşıyor.",
                            "sku": product.sku,
                            "available": stock.quantity,
                            "requested": requested_item.quantity,
                        },
                    )
                cart.items.append(
                    HostCartItem(
                        quantity=requested_item.quantity,
                        unit_price=price.amount,
                        product=product,
                    )
                )

            session.flush()
            result = confirm_cart_in_transaction(session, cart)
    return result


@router.get("/{cart_id}", response_model=CartRead)
def read_cart(cart_id: UUID, session: Session = Depends(get_session)) -> CartRead:
    return cart_response(session, get_cart(session, cart_id))


@router.post("/{cart_id}/items", response_model=CartRead)
def add_cart_item(
    cart_id: UUID,
    item_request: AddCartItemRequest,
    session: Session = Depends(get_session),
) -> CartRead:
    with session.begin():
        cart = get_cart(session, cart_id, lock=True)
        require_active_cart(cart)
        product = session.scalar(
            select(Product)
            .where(Product.sku == item_request.sku)
            .with_for_update()
        )
        if product is None:
            raise HTTPException(status_code=404, detail="Ürün bulunamadı.")
        price = latest_price(session, product.id, lock=True)
        stock = latest_stock(session, product.id, lock=True)
        if price is None:
            raise HTTPException(status_code=409, detail="Ürünün güncel fiyatı bulunamadı.")
        if stock is None:
            raise HTTPException(status_code=409, detail="Ürünün stok bilgisi bulunamadı.")

        cart_item = session.get(HostCartItem, (cart.id, product.id))
        existing_quantity = cart_item.quantity if cart_item is not None else 0
        if cart_item is not None and cart_item.unit_price != price.amount:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Ürünün fiyatı sepete eklendikten sonra değişti.",
                    "sku": product.sku,
                    "cart_price": str(cart_item.unit_price),
                    "current_price": str(price.amount),
                },
            )
        requested_total = existing_quantity + item_request.quantity
        if requested_total > stock.quantity:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "İstenen miktar mevcut stoğu aşıyor.",
                    "sku": product.sku,
                    "available": stock.quantity,
                },
            )
        if cart_item is None:
            cart.items.append(
                HostCartItem(
                    quantity=item_request.quantity,
                    unit_price=price.amount,
                    product=product,
                )
            )
        else:
            cart_item.quantity = requested_total
        cart.updated_at = datetime.now(timezone.utc)
        session.flush()
        result = cart_response(session, cart)
    return result


@router.delete("/{cart_id}/items/{sku}", response_model=CartRead)
def remove_cart_item(
    cart_id: UUID,
    sku: str,
    session: Session = Depends(get_session),
) -> CartRead:
    with session.begin():
        cart = get_cart(session, cart_id, lock=True)
        require_active_cart(cart)
        cart_item = next(
            (item for item in cart.items if item.product.sku == sku),
            None,
        )
        if cart_item is None:
            raise HTTPException(status_code=404, detail="Ürün sepette bulunamadı.")
        cart.items.remove(cart_item)
        cart.updated_at = datetime.now(timezone.utc)
        session.flush()
        result = cart_response(session, cart)
    return result


@router.post("/{cart_id}/confirm", response_model=CartRead)
def confirm_cart(
    cart_id: UUID,
    session: Session = Depends(get_session),
) -> CartRead:
    with session.begin():
        cart = get_cart(session, cart_id, lock=True)
        result = confirm_cart_in_transaction(session, cart)
    return result
