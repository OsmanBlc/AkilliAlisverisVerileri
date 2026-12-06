import unittest
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import get_session
from app.import_products import import_products
from app.models import Base, Product, Stock
from host_backend.main import app


class HostCartTests(unittest.TestCase):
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
        with self.sessions.begin() as session:
            import_products(
                session,
                [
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
                ],
            )

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.engine.dispose()

    def create_cart(self) -> UUID:
        response = self.client.post("/api/v1/carts")
        self.assertEqual(response.status_code, 201)
        return UUID(response.json()["id"])

    def add_product(self, cart_id: UUID, quantity: int):
        return self.client.post(
            f"/api/v1/carts/{cart_id}/items",
            json={"sku": "SKU-ONE", "quantity": quantity},
        )

    def test_cart_add_remove_and_stock_limit(self) -> None:
        cart_id = self.create_cart()
        oversell = self.add_product(cart_id, 9)
        self.assertEqual(oversell.status_code, 409)

        added = self.add_product(cart_id, 3)
        self.assertEqual(added.status_code, 200)
        self.assertEqual(added.json()["total"], "106.50")
        removed = self.client.delete(f"/api/v1/carts/{cart_id}/items/SKU-ONE")
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(removed.json()["items"], [])
        self.assertEqual(removed.json()["total"], "0.00")

    def test_confirmation_decrements_stock_in_transaction(self) -> None:
        cart_id = self.create_cart()
        self.assertEqual(self.add_product(cart_id, 2).status_code, 200)

        confirmed = self.client.post(f"/api/v1/carts/{cart_id}/confirm")
        self.assertEqual(confirmed.status_code, 200)
        self.assertEqual(confirmed.json()["status"], "confirmed")
        self.assertEqual(confirmed.json()["items"][0]["stock"], 6)
        self.assertEqual(
            self.client.post(f"/api/v1/carts/{cart_id}/confirm").status_code,
            409,
        )
        self.assertEqual(
            self.client.post(f"/api/v1/carts/{cart_id}/items", json={"sku": "SKU-ONE", "quantity": 1}).status_code,
            409,
        )

    def test_changed_price_rejects_confirmation_without_stock_update(self) -> None:
        cart_id = self.create_cart()
        self.assertEqual(self.add_product(cart_id, 2).status_code, 200)
        changed_record = {
            "product_id": "SKU-ONE",
            "name": "Süt",
            "brand": "Marka",
            "category": "Gıda",
            "subcategory": "Süt ürünleri",
            "price_tl": 39.9,
            "unit": "1 L",
            "stock_quantity": 8,
            "allergens": ["süt"],
            "diet_labels": ["glutensiz"],
        }
        with self.sessions.begin() as session:
            import_products(session, [changed_record])

        rejected = self.client.post(f"/api/v1/carts/{cart_id}/confirm")
        self.assertEqual(rejected.status_code, 409)
        self.assertEqual(rejected.json()["detail"]["price_changes"][0]["sku"], "SKU-ONE")
        current_cart = self.client.get(f"/api/v1/carts/{cart_id}").json()
        self.assertEqual(current_cart["status"], "active")
        self.assertTrue(current_cart["price_changed"])

        with self.sessions() as session:
            product = session.scalar(select(Product).where(Product.sku == "SKU-ONE"))
            assert product is not None
            stocks = list(
                session.scalars(
                    select(Stock)
                    .where(Stock.product_id == product.id)
                    .order_by(Stock.id)
                )
            )
        self.assertEqual([stock.quantity for stock in stocks], [8])

    def test_changed_stock_rejects_confirmation_without_decrementing_it(self) -> None:
        cart_id = self.create_cart()
        self.assertEqual(self.add_product(cart_id, 2).status_code, 200)
        changed_record = {
            "product_id": "SKU-ONE",
            "name": "Süt",
            "brand": "Marka",
            "category": "Gıda",
            "subcategory": "Süt ürünleri",
            "price_tl": 35.5,
            "unit": "1 L",
            "stock_quantity": 1,
            "allergens": ["süt"],
            "diet_labels": ["glutensiz"],
        }
        with self.sessions.begin() as session:
            import_products(session, [changed_record])

        rejected = self.client.post(f"/api/v1/carts/{cart_id}/confirm")
        self.assertEqual(rejected.status_code, 409)
        self.assertIn("stoğu aşıyor", rejected.json()["detail"]["message"])
        current_cart = self.client.get(f"/api/v1/carts/{cart_id}").json()
        self.assertEqual(current_cart["status"], "active")
        self.assertEqual(current_cart["items"][0]["stock"], 1)

        with self.sessions() as session:
            product = session.scalar(select(Product).where(Product.sku == "SKU-ONE"))
            assert product is not None
            stocks = list(
                session.scalars(
                    select(Stock)
                    .where(Stock.product_id == product.id)
                    .order_by(Stock.id)
                )
            )
        self.assertEqual([stock.quantity for stock in stocks], [8, 1])


if __name__ == "__main__":
    unittest.main()
