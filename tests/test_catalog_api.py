import os
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.import_products import import_products
from app.main import app
from app.models import Base
from app.database import get_session


class FakeHostBackendResponse:
    content = b'{"answer":"ok","recommendations":[{"sku":"SKU-MILK"}]}'
    status_code = 201
    headers = {"content-type": "application/json"}


class FakeAsyncClient:
    calls = []

    def __init__(self, timeout: float) -> None:
        self.timeout = timeout

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return None

    async def post(self, url: str, json: dict, headers: dict) -> FakeHostBackendResponse:
        self.calls.append({"url": url, "json": json, "headers": headers})
        return FakeHostBackendResponse()


class OfflineAsyncClient:
    def __init__(self, timeout: float) -> None:
        self.timeout = timeout

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return None

    async def post(self, url: str, json: dict, headers: dict):
        raise httpx.ConnectError(
            "Host backend is unavailable",
            request=httpx.Request("POST", url),
        )


class FakeCheckoutResponse:
    content = b'{"id":"c0f1f30f-2967-422d-a2ae-ff4899224879","status":"confirmed","items":[{"sku":"SKU-MILK","quantity":2}]}'
    status_code = 200
    headers = {"content-type": "application/json"}


class FakeCheckoutClient:
    calls = []

    def __init__(self, timeout: float) -> None:
        self.timeout = timeout

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return None

    async def post(self, url: str, json: dict, headers: dict) -> FakeCheckoutResponse:
        self.calls.append({"url": url, "json": json, "headers": headers})
        return FakeCheckoutResponse()


class FakeCheckoutConflictResponse:
    content = b'{"detail":{"message":"Stok yetersiz.","sku":"SKU-MILK","available":1,"requested":2}}'
    status_code = 409
    headers = {"content-type": "application/json"}


class FakeCheckoutConflictClient(FakeCheckoutClient):
    async def post(self, url: str, json: dict, headers: dict) -> FakeCheckoutConflictResponse:
        self.calls.append({"url": url, "json": json, "headers": headers})
        return FakeCheckoutConflictResponse()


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
        FakeAsyncClient.calls.clear()
        FakeCheckoutClient.calls.clear()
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
        self.assertIn("/api/v1/widget/query", openapi.json()["paths"])

    def test_widget_proxy_forwards_payload_with_server_side_api_key(self) -> None:
        payload = {
            "query": "kahvaltı önerileri",
            "locale": "tr-TR",
            "context": {"page": "/"},
        }
        with (
            patch.dict(
                os.environ,
                {
                    "HOST_BACKEND_URL": "http://host-backend.test/",
                    "HOST_API_KEY": "private-host-key",
                },
                clear=False,
            ),
            patch("app.main.httpx.AsyncClient", FakeAsyncClient),
        ):
            response = self.client.post("/api/v1/widget/query", json=payload)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["recommendations"], [{"sku": "SKU-MILK"}])
        self.assertEqual(FakeAsyncClient.calls, [{
            "url": "http://host-backend.test/widget/query",
            "json": payload,
            "headers": {"X-API-Key": "private-host-key"},
        }])

    def test_widget_proxy_requires_server_side_api_key(self) -> None:
        with patch.dict(os.environ, {"HOST_API_KEY": ""}, clear=False):
            response = self.client.post(
                "/api/v1/widget/query",
                json={"query": "süt"},
            )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(FakeAsyncClient.calls, [])

    def test_catalog_remains_available_when_widget_backend_is_unavailable(self) -> None:
        with (
            patch.dict(
                os.environ,
                {
                    "HOST_BACKEND_URL": "http://host-backend.test",
                    "HOST_API_KEY": "private-host-key",
                },
                clear=False,
            ),
            patch("app.main.httpx.AsyncClient", OfflineAsyncClient),
        ):
            widget = self.client.post(
                "/api/v1/widget/query",
                json={"query": "süt"},
            )

        self.assertEqual(widget.status_code, 502)
        self.assertEqual(self.client.get("/api/v1/products").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/categories").status_code, 200)
        search = self.client.get("/api/v1/products/search", params={"q": "süt"})
        self.assertEqual(search.status_code, 200)
        self.assertEqual(len(search.json()), 2)

    def test_checkout_proxy_forwards_confirmed_cart_to_host_backend(self) -> None:
        checkout = {
            "checkout_id": "c0f1f30f-2967-422d-a2ae-ff4899224879",
            "items": [
                {"sku": "SKU-MILK", "quantity": 2, "expected_unit_price": "35.50"}
            ],
        }
        with (
            patch.dict(
                os.environ,
                {
                    "HOST_BACKEND_URL": "http://host-backend.test/",
                    "HOST_API_KEY": "private-host-key",
                },
                clear=False,
            ),
            patch("app.main.httpx.AsyncClient", FakeCheckoutClient),
        ):
            response = self.client.post("/api/v1/host-carts/checkout", json=checkout)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "confirmed")
        self.assertEqual(FakeCheckoutClient.calls, [{
            "url": "http://host-backend.test/api/v1/carts/checkout",
            "json": checkout,
            "headers": {"X-API-Key": "private-host-key"},
        }])

    def test_checkout_proxy_preserves_host_backend_conflict_details(self) -> None:
        checkout = {
            "checkout_id": "c0f1f30f-2967-422d-a2ae-ff4899224879",
            "items": [
                {"sku": "SKU-MILK", "quantity": 2, "expected_unit_price": "35.50"}
            ],
        }
        with (
            patch.dict(
                os.environ,
                {
                    "HOST_BACKEND_URL": "http://host-backend.test",
                    "HOST_API_KEY": "private-host-key",
                },
                clear=False,
            ),
            patch("app.main.httpx.AsyncClient", FakeCheckoutConflictClient),
        ):
            response = self.client.post("/api/v1/host-carts/checkout", json=checkout)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"]["available"], 1)
        self.assertEqual(response.json()["detail"]["requested"], 2)


if __name__ == "__main__":
    unittest.main()
