from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import get_session
from app.import_products import import_products
from app.main import app as storefront_app
from app.models import Base
from host_backend.main import app as host_backend_app


@pytest.fixture
def api_clients(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)

    def override_session():
        with sessions() as session:
            yield session

    monkeypatch.setenv("HOST_API_KEY", "pytest-host-key")
    monkeypatch.setenv("HOST_BACKEND_URL", "http://host-backend.test")
    monkeypatch.setenv("IKWIW_API_URL", "https://ikwiw.test/widget")
    monkeypatch.setenv("IKWIW_API_KEY", "pytest-ikwiw-key")
    storefront_app.dependency_overrides[get_session] = override_session
    host_backend_app.dependency_overrides[get_session] = override_session

    try:
        with sessions.begin() as session:
            import_products(
                session,
                [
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
                        "product_id": "SKU-OAT",
                        "name": "Yulaf",
                        "brand": "Marka",
                        "category": "Gıda",
                        "subcategory": "Kahvaltılık",
                        "price_tl": 28,
                        "unit": "500 g",
                        "stock_quantity": 5,
                        "allergens": [],
                        "diet_labels": ["vegan"],
                    },
                ],
            )
        with (
            TestClient(storefront_app) as storefront,
            TestClient(host_backend_app) as host_backend,
        ):
            yield SimpleNamespace(
                storefront=storefront,
                host_backend=host_backend,
                host_backend_url="http://host-backend.test",
                ikwiw_url="https://ikwiw.test/widget",
            )
    finally:
        storefront_app.dependency_overrides.pop(get_session, None)
        host_backend_app.dependency_overrides.pop(get_session, None)
        engine.dispose()


def test_search_price_stock_cart_add_and_confirmation(api_clients):
    storefront = api_clients.storefront
    host_backend = api_clients.host_backend

    search = storefront.get("/api/v1/products/search", params={"q": "Süt"})
    assert search.status_code == 200
    assert [product["sku"] for product in search.json()] == ["SKU-MILK"]

    price = storefront.get("/api/v1/products/SKU-MILK/price")
    stock = storefront.get("/api/v1/products/SKU-MILK/stock")
    assert price.status_code == 200
    assert price.json()["amount"] == "35.50"
    assert stock.status_code == 200
    assert stock.json()["quantity"] == 8

    created = host_backend.post("/api/v1/carts")
    assert created.status_code == 201
    cart_id = created.json()["id"]
    added = host_backend.post(
        f"/api/v1/carts/{cart_id}/items",
        json={"sku": "SKU-MILK", "quantity": 2},
    )
    assert added.status_code == 200
    assert added.json()["total"] == "71.00"

    confirmed = host_backend.post(f"/api/v1/carts/{cart_id}/confirm")
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "confirmed"
    assert confirmed.json()["items"][0]["stock"] == 6
    assert storefront.get("/api/v1/products/SKU-MILK/stock").json()["quantity"] == 6


def test_widget_recommendation_can_be_checked_out_through_host_backend(
    api_clients,
    monkeypatch,
):
    class InProcessAsyncClient:
        def __init__(self, timeout: float):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

        async def post(self, url: str, json: dict, headers: dict):
            if url == api_clients.ikwiw_url:
                return httpx.Response(
                    200,
                    json={
                        "answer": "Sana süt öneriyorum.",
                        "recommendations": [{"sku": "SKU-MILK"}],
                    },
                )
            if url == f"{api_clients.host_backend_url}/widget/query":
                return api_clients.host_backend.post(
                    "/widget/query",
                    json=json,
                    headers=headers,
                )
            if url == f"{api_clients.host_backend_url}/api/v1/carts/checkout":
                return api_clients.host_backend.post(
                    "/api/v1/carts/checkout",
                    json=json,
                    headers=headers,
                )
            raise AssertionError(f"Unexpected backend URL: {url}")

    monkeypatch.setattr("app.main.httpx.AsyncClient", InProcessAsyncClient)
    widget = api_clients.storefront.post(
        "/api/v1/widget/query",
        json={"query": "kahvaltı önerileri", "locale": "tr-TR"},
    )
    assert widget.status_code == 200
    recommendation = widget.json()["recommendations"][0]
    assert recommendation["sku"] == "SKU-MILK"

    checkout_id = str(uuid4())
    checkout = api_clients.storefront.post(
        "/api/v1/host-carts/checkout",
        json={
            "checkout_id": checkout_id,
            "items": [
                {
                    "sku": recommendation["sku"],
                    "quantity": 2,
                    "expected_unit_price": "35.50",
                }
            ],
        },
    )
    assert checkout.status_code == 200
    assert checkout.json()["id"] == checkout_id
    assert checkout.json()["status"] == "confirmed"
    assert checkout.json()["items"][0]["quantity"] == 2
    assert api_clients.storefront.get(
        "/api/v1/products/SKU-MILK/stock"
    ).json()["quantity"] == 6


def test_checkout_rejects_insufficient_stock_and_changed_price(api_clients):
    insufficient_stock = api_clients.host_backend.post(
        "/api/v1/carts/checkout",
        json={
            "checkout_id": str(uuid4()),
            "items": [
                {
                    "sku": "SKU-MILK",
                    "quantity": 9,
                    "expected_unit_price": "35.50",
                }
            ],
        },
    )
    assert insufficient_stock.status_code == 409
    assert insufficient_stock.json()["detail"]["available"] == 8
    assert insufficient_stock.json()["detail"]["requested"] == 9

    changed_price = api_clients.host_backend.post(
        "/api/v1/carts/checkout",
        json={
            "checkout_id": str(uuid4()),
            "items": [
                {
                    "sku": "SKU-MILK",
                    "quantity": 1,
                    "expected_unit_price": "99.99",
                }
            ],
        },
    )
    assert changed_price.status_code == 409
    assert changed_price.json()["detail"]["sku"] == "SKU-MILK"
    assert changed_price.json()["detail"]["current_price"] == "35.50"
    assert api_clients.storefront.get(
        "/api/v1/products/SKU-MILK/stock"
    ).json()["quantity"] == 8


def test_host_backend_rejects_invalid_widget_api_key(api_clients):
    response = api_clients.host_backend.post(
        "/widget/query",
        json={"query": "Süt"},
        headers={"X-API-Key": "invalid-pytest-key"},
    )
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("failure", "expected_status"),
    [("connection", 502), ("timeout", 504)],
)
def test_widget_backend_failures_do_not_break_catalog(
    api_clients,
    monkeypatch,
    failure,
    expected_status,
):
    class FailingAsyncClient:
        def __init__(self, timeout: float):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

        async def post(self, url: str, json: dict, headers: dict):
            request = httpx.Request("POST", url)
            if failure == "timeout":
                raise httpx.TimeoutException("IKWIW request timed out", request=request)
            raise httpx.ConnectError("Host backend is unavailable", request=request)

    monkeypatch.setattr("app.main.httpx.AsyncClient", FailingAsyncClient)
    widget = api_clients.storefront.post(
        "/api/v1/widget/query",
        json={"query": "Süt"},
    )
    assert widget.status_code == expected_status
    assert api_clients.storefront.get("/api/v1/products").status_code == 200
    assert api_clients.storefront.get("/api/v1/categories").status_code == 200
    assert api_clients.storefront.get(
        "/api/v1/products/search",
        params={"q": "Süt"},
    ).status_code == 200
    assert api_clients.storefront.get(
        "/api/v1/products/SKU-MILK/price"
    ).status_code == 200
    assert api_clients.storefront.get(
        "/api/v1/products/SKU-MILK/stock"
    ).status_code == 200
