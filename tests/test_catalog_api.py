import unittest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.import_products import import_products
from app.main import app
from app.models import Base
from app.database import get_session


class CatalogApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

        def override_session():
            with self.sessions() as session:
                yield session

        app.dependency_overrides[get_session] = override_session
        self.client = TestClient(app)
        records = [
            {
                "product_id": "SKU-MILK",
                "name": "Süt",
                "brand": "Marka",
                "category": "Gıda",
                "subcategory": "Süt ürünleri",
                "price_tl": 35.5,
                "unit": "1 L",
                "stock_quantity": 8,
                "allergens": ["süt"],
                "diet_labels": ["glutensiz"],
            },
            {
                "product_id": "SKU-LACTOSE-FREE",
                "name": "Laktozsuz Süt",
                "brand": "Marka",
                "category": "Gıda",
                "subcategory": "Süt ürünleri",
                "price_tl": 42,
                "unit": "1 L",
                "stock_quantity": 4,
                "allergens": ["süt"],
                "diet_labels": ["glutensiz"],
            },
        ]
        with self.sessions.begin() as session:
            import_products(session, records)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.engine.dispose()

    def test_search_details_price_stock_and_alternatives(self) -> None:
        search = self.client.get("/api/v1/products/search", params={"q": "süt"})
        self.assertEqual(search.status_code, 200)
        self.assertEqual(len(search.json()), 2)

        detail = self.client.get("/api/v1/products/SKU-MILK")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["price"]["amount"], "35.50")
        self.assertEqual(detail.json()["stock"]["quantity"], 8)

        price = self.client.get("/api/v1/products/SKU-MILK/price")
        stock = self.client.get("/api/v1/products/SKU-MILK/stock")
        alternatives = self.client.get("/api/v1/products/SKU-MILK/alternatives")
        self.assertEqual(price.json()["amount"], "35.50")
        self.assertEqual(stock.json()["quantity"], 8)
        self.assertEqual([item["sku"] for item in alternatives.json()], ["SKU-LACTOSE-FREE"])

    def test_categories_and_missing_product(self) -> None:
        categories = self.client.get("/api/v1/categories")
        self.assertEqual(categories.status_code, 200)
        self.assertTrue(any(item["name"] == "Gıda" for item in categories.json()))
        self.assertEqual(
            self.client.get("/api/v1/products/UNKNOWN").status_code,
            404,
        )

    def test_swagger_documents_catalog_routes(self) -> None:
        self.assertEqual(self.client.get("/docs").status_code, 200)
        openapi = self.client.get("/openapi.json")
        self.assertEqual(openapi.status_code, 200)
        self.assertIn("/api/v1/products/search", openapi.json()["paths"])


if __name__ == "__main__":
    unittest.main()
