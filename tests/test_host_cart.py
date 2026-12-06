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

    def test_checkout_confirms_atomically_and_retries_idempotently(self) -> None:
        checkout = {
            "checkout_id": "c0f1f30f-2967-422d-a2ae-ff4899224879",
            "items": [
                {
                    "sku": "SKU-ONE",
                    "quantity": 2,
                    "expected_unit_price": "35.50",
                }
            ],
        }

        first = self.client.post("/api/v1/carts/checkout", json=checkout)
        retry = self.client.post("/api/v1/carts/checkout", json=checkout)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(first.json()["status"], "confirmed")
        self.assertEqual(first.json()["items"][0]["sku"], "SKU-ONE")
        self.assertEqual(first.json()["items"][0]["quantity"], 2)
        self.assertEqual(retry.json()["id"], checkout["checkout_id"])
        self.assertEqual(retry.json()["status"], "confirmed")
        self.assertEqual(retry.json()["items"][0]["stock"], 6)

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
        self.assertEqual([stock.quantity for stock in stocks], [8, 6])

    def test_checkout_rejects_stale_price_without_changing_stock(self) -> None:
        checkout = {
            "checkout_id": "3a30dd26-0ccd-4db4-b4b2-a2ecee816e25",
            "items": [
                {
                    "sku": "SKU-ONE",
                    "quantity": 2,
                    "expected_unit_price": "34.00",
                }
            ],
        }

        response = self.client.post("/api/v1/carts/checkout", json=checkout)

        self.assertEqual(response.status_code, 409)
        self.assertIn("fiyatı değişti", response.json()["detail"]["message"])
        self.assertEqual(
            self.client.get("/api/v1/products/SKU-ONE/stock").json()["quantity"],
            8,
        )

    def test_checkout_reports_insufficient_stock_without_partial_confirmation(self) -> None:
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

        response = self.client.post(
            "/api/v1/carts/checkout",
            json={
                "checkout_id": "6dc4a5a2-f50a-42ef-89ba-41f1d8d2bab2",
                "items": [
                    {"sku": "SKU-ONE", "quantity": 2, "expected_unit_price": "35.50"}
                ],
            },
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"]["available"], 1)
        self.assertEqual(response.json()["detail"]["requested"], 2)
        self.assertEqual(
            self.client.get("/api/v1/products/SKU-ONE/stock").json()["quantity"],
            1,
        )

    def test_checkout_rejects_duplicate_products(self) -> None:
        response = self.client.post(
            "/api/v1/carts/checkout",
            json={
                "checkout_id": "c3ed8ef5-c946-4320-9c2a-0eecb8162cab",
                "items": [
                    {"sku": "SKU-ONE", "quantity": 1, "expected_unit_price": "35.50"},
                    {"sku": "SKU-ONE", "quantity": 1, "expected_unit_price": "35.50"},
                ],
            },
        )

        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
