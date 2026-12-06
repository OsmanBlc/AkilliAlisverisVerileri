import unittest
from decimal import Decimal

from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session

from app.import_products import import_products
from app.models import Allergen, Base, DietLabel, Price, Product, Stock


class CatalogImportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)

    def tearDown(self) -> None:
        self.session.close()
        self.engine.dispose()

    def test_import_normalizes_catalog_and_reimport_is_idempotent(self) -> None:
        records = [
            {
                "product_id": "SKU-ONE",
                "name": "Süt",
                "brand": "Marka",
                "category": "Gıda",
                "subcategory": "Süt ürünleri",
                "price_tl": 35.5,
                "unit": "1 L",
                "stock_quantity": 8,
                "allergens": ["süt"],
                "diet_labels": ["glutensiz"],
            }
        ]

        self.assertEqual(import_products(self.session, records), 1)
        self.session.commit()
        self.assertEqual(import_products(self.session, records), 1)
        self.session.commit()

        product = self.session.scalar(select(Product).where(Product.sku == "SKU-ONE"))
        self.assertIsNotNone(product)
        assert product is not None
        self.assertEqual(product.brand.name, "Marka")
        self.assertEqual(product.category.name, "Süt ürünleri")
        self.assertEqual([item.name for item in product.allergens], ["süt"])
        self.assertEqual([item.name for item in product.diet_labels], ["glutensiz"])
        self.assertEqual(self.session.scalar(select(func.count(Price.id))), 1)
        self.assertEqual(self.session.scalar(select(func.count(Stock.id))), 1)
        self.assertEqual(self.session.scalar(select(func.count(Allergen.id))), 1)
        self.assertEqual(self.session.scalar(select(func.count(DietLabel.id))), 1)

    def test_import_records_price_and_stock_changes(self) -> None:
        record = {
            "product_id": "SKU-ONE",
            "name": "Süt",
            "brand": "Marka",
            "category": "Gıda",
            "subcategory": "Süt ürünleri",
            "price_tl": 35.5,
            "unit": "1 L",
            "stock_quantity": 8,
            "allergens": [],
            "diet_labels": [],
        }
        import_products(self.session, [record])
        self.session.commit()

        changed_record = {**record, "price_tl": 39.9, "stock_quantity": 3}
        import_products(self.session, [changed_record])
        self.session.commit()

        prices = list(self.session.scalars(select(Price).order_by(Price.id)))
        stocks = list(self.session.scalars(select(Stock).order_by(Stock.id)))
        self.assertEqual([price.amount for price in prices], [Decimal("35.50"), Decimal("39.90")])
        self.assertEqual([stock.quantity for stock in stocks], [8, 3])

    def test_import_query_count_stays_bounded_as_product_count_grows(self) -> None:
        records = [
            {
                "product_id": f"SKU-{index:03}",
                "name": f"Ürün {index}",
                "brand": "Marka",
                "category": "Gıda",
                "subcategory": "Temel gıda",
                "price_tl": 10 + index,
                "unit": "1 adet",
                "stock_quantity": 20,
                "allergens": [],
                "diet_labels": [],
            }
            for index in range(50)
        ]
        select_count = 0

        def count_selects(connection, cursor, statement, parameters, context, executemany):
            nonlocal select_count
            if statement.lstrip().upper().startswith("SELECT"):
                select_count += 1

        event.listen(self.engine, "before_cursor_execute", count_selects)
        try:
            import_products(self.session, records)
            self.session.commit()
        finally:
            event.remove(self.engine, "before_cursor_execute", count_selects)

        self.assertLessEqual(select_count, 8)


if __name__ == "__main__":
    unittest.main()
