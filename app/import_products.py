import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import SessionLocal
from app.models import Allergen, Brand, Category, DietLabel, Price, Product, Stock


def import_products(session: Session, records: list[dict[str, Any]]) -> int:
    if not records:
        return 0

    sku_values = [row["product_id"] for row in records]
    if len(set(sku_values)) != len(sku_values):
        raise ValueError("Ürün aktarımında tekrarlanan product_id değeri var.")

    brands = {brand.name: brand for brand in session.scalars(select(Brand))}
    categories = {
        (
            category.parent.name if category.parent is not None else None,
            category.name,
        ): category
        for category in session.scalars(
            select(Category).options(selectinload(Category.parent))
        )
    }
    allergens = {item.name: item for item in session.scalars(select(Allergen))}
    diet_labels = {item.name: item for item in session.scalars(select(DietLabel))}
    products = {
        item.sku: item
        for item in session.scalars(
            select(Product)
            .where(Product.sku.in_(sku_values))
            .order_by(Product.id)
            .with_for_update()
        )
    }

    for row in records:
        brand_name = row["brand"]
        brand = brands.get(brand_name)
        if brand is None:
            brand = Brand(name=brand_name)
            session.add(brand)
            brands[brand_name] = brand

        parent_name = row["category"]
        parent = categories.get((None, parent_name))
        if parent is None:
            parent = Category(name=parent_name)
            session.add(parent)
            categories[(None, parent_name)] = parent

        category_name = row.get("subcategory") or parent_name
        category = categories.get((parent_name, category_name))
        if category is None:
            category = Category(name=category_name, parent=parent)
            session.add(category)
            categories[(parent_name, category_name)] = category

        product = products.get(row["product_id"])
        if product is None:
            product = Product(sku=row["product_id"])
            session.add(product)
            products[row["product_id"]] = product
        product.name = row["name"]
        product.unit = row["unit"]
        product.data_source = row.get("data_source", "synthetic")
        product.brand = brand
        product.category = category

        product_allergens = []
        for name in dict.fromkeys(row.get("allergens", [])):
            allergen = allergens.get(name)
            if allergen is None:
                allergen = Allergen(name=name)
                session.add(allergen)
                allergens[name] = allergen
            product_allergens.append(allergen)
        product.allergens = product_allergens

        product_diet_labels = []
        for name in dict.fromkeys(row.get("diet_labels", [])):
            diet_label = diet_labels.get(name)
            if diet_label is None:
                diet_label = DietLabel(name=name)
                session.add(diet_label)
                diet_labels[name] = diet_label
            product_diet_labels.append(diet_label)
        product.diet_labels = product_diet_labels

    session.flush()
    product_ids = [products[sku].id for sku in sku_values]
    latest_prices = {}
    for price in session.scalars(
        select(Price)
        .where(Price.product_id.in_(product_ids))
        .order_by(Price.product_id, Price.recorded_at.desc(), Price.id.desc())
    ):
        latest_prices.setdefault(price.product_id, price)

    latest_stocks = {}
    for stock in session.scalars(
        select(Stock)
        .where(Stock.product_id.in_(product_ids))
        .order_by(Stock.product_id, Stock.recorded_at.desc(), Stock.id.desc())
    ):
        latest_stocks.setdefault(stock.product_id, stock)

    for row in records:
        product_id = products[row["product_id"]].id
        price_amount = Decimal(str(row["price_tl"]))
        latest_price = latest_prices.get(product_id)
        if latest_price is None or latest_price.amount != price_amount:
            session.add(
                Price(
                    product_id=product_id,
                    amount=price_amount,
                    recorded_at=datetime.now(timezone.utc),
                )
            )

        quantity = int(row["stock_quantity"])
        latest_stock = latest_stocks.get(product_id)
        if latest_stock is None or latest_stock.quantity != quantity:
            session.add(
                Stock(
                    product_id=product_id,
                    quantity=quantity,
                    recorded_at=datetime.now(timezone.utc),
                )
            )

    return len(records)


def import_file(source: Path) -> int:
    with source.open(encoding="utf-8") as file:
        records = json.load(file)
    if not isinstance(records, list):
        raise ValueError(f"{source} bir JSON ürün listesi içermelidir.")
    with SessionLocal.begin() as session:
        return import_products(session, records)


def main() -> None:
    source = Path(__file__).resolve().parents[1] / "products.json"
    count = import_file(source)
    print(f"{count} ürün kataloğa aktarıldı: {source}")


if __name__ == "__main__":
    main()
