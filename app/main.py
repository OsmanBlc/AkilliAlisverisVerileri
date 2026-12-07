import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_session
from app.models import Category, Price, Product, Stock
from app.schemas import CategoryRead, PriceRead, ProductRead, StockRead
from host_backend.cart_schemas import CheckoutCartRequest

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI):
    client = httpx.AsyncClient()
    application.state.http_client = client
    try:
        yield
    finally:
        await client.aclose()


app = FastAPI(
    title="Akıllı Alışveriş Katalog API",
    description="Ürün, fiyat, stok ve kategori sorgulama servisi.",
    version="1.0.0",
    lifespan=lifespan,
)

MAX_WIDGET_REQUEST_BYTES = 1_000_000


@app.get("/health", tags=["health"])
def health(session: Session = Depends(get_session)) -> dict[str, str]:
    session.execute(select(1))
    return {"status": "ok"}


def product_query() -> Select:
    latest_price_id = (
        select(Price.id)
        .where(Price.product_id == Product.id)
        .order_by(Price.recorded_at.desc(), Price.id.desc())
        .limit(1)
        .correlate(Product)
        .scalar_subquery()
    )
    latest_stock_id = (
        select(Stock.id)
        .where(Stock.product_id == Product.id)
        .order_by(Stock.recorded_at.desc(), Stock.id.desc())
        .limit(1)
        .correlate(Product)
        .scalar_subquery()
    )
    return (
        select(Product, Price, Stock)
        .outerjoin(Price, Price.id == latest_price_id)
        .outerjoin(Stock, Stock.id == latest_stock_id)
        .options(
            selectinload(Product.brand),
            selectinload(Product.category),
            selectinload(Product.allergens),
            selectinload(Product.diet_labels),
        )
    )


def read_products(statement: Select, session: Session) -> list[ProductRead]:
    rows = session.execute(statement.order_by(Product.name, Product.sku)).all()
    return [
        ProductRead.model_validate(product).model_copy(
            update={
                "price": PriceRead.model_validate(price) if price is not None else None,
                "stock": StockRead.model_validate(stock) if stock is not None else None,
            }
        )
        for product, price, stock in rows
    ]


def apply_category_filter(statement: Select, category_id: int | None) -> Select:
    if category_id is None:
        return statement
    child_category_ids = select(Category.id).where(Category.parent_id == category_id)
    return statement.where(
        or_(
            Product.category_id == category_id,
            Product.category_id.in_(child_category_ids),
        )
    )


@app.get("/api/v1/products", response_model=list[ProductRead], tags=["products"])
def list_products(
    search: str | None = Query(default=None, max_length=100),
    category_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
) -> list[ProductRead]:
    statement = apply_category_filter(product_query(), category_id)
    term = search.strip() if search else ""
    if term:
        pattern = f"%{term}%"
        statement = statement.where(
            or_(Product.name.ilike(pattern), Product.sku.ilike(pattern))
        )
    statement = statement.limit(limit).offset(offset)
    return read_products(statement, session)


@app.get("/api/v1/products/search", response_model=list[ProductRead], tags=["products"])
def search_products(
    q: str = Query(min_length=1, max_length=100),
    category_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_session),
) -> list[ProductRead]:
    term = q.strip()
    if not term:
        raise HTTPException(status_code=422, detail="Arama terimi boş olamaz.")
    statement = product_query().where(
        or_(Product.name.ilike(f"%{term}%"), Product.sku.ilike(f"%{term}%"))
    )
    return read_products(
        apply_category_filter(statement, category_id).limit(limit),
        session,
    )


@app.get("/api/v1/products/{sku}", response_model=ProductRead, tags=["products"])
def get_product(sku: str, session: Session = Depends(get_session)) -> ProductRead:
    products = read_products(
        product_query().where(Product.sku == sku).limit(1),
        session,
    )
    if not products:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı.")
    return products[0]


@app.get(
    "/api/v1/products/{sku}/price",
    response_model=PriceRead,
    tags=["prices and stock"],
)
def get_product_price(sku: str, session: Session = Depends(get_session)) -> PriceRead:
    product = session.scalar(select(Product).where(Product.sku == sku))
    if product is None:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı.")
    price = session.scalar(
        select(Price)
        .where(Price.product_id == product.id)
        .order_by(Price.recorded_at.desc(), Price.id.desc())
        .limit(1)
    )
    if price is None:
        raise HTTPException(status_code=404, detail="Ürün için fiyat kaydı bulunamadı.")
    return PriceRead.model_validate(price)


@app.get(
    "/api/v1/products/{sku}/stock",
    response_model=StockRead,
    tags=["prices and stock"],
)
def get_product_stock(sku: str, session: Session = Depends(get_session)) -> StockRead:
    product = session.scalar(select(Product).where(Product.sku == sku))
    if product is None:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı.")
    stock = session.scalar(
        select(Stock)
        .where(Stock.product_id == product.id)
        .order_by(Stock.recorded_at.desc(), Stock.id.desc())
        .limit(1)
    )
    if stock is None:
        raise HTTPException(status_code=404, detail="Ürün için stok kaydı bulunamadı.")
    return StockRead.model_validate(stock)


@app.get("/api/v1/categories", response_model=list[CategoryRead], tags=["categories"])
def list_categories(session: Session = Depends(get_session)) -> list[CategoryRead]:
    categories = session.scalars(select(Category).order_by(Category.name)).all()
    return [CategoryRead.model_validate(category) for category in categories]


@app.post("/api/v1/widget/query", tags=["widget"])
async def query_widget(request: Request) -> Response:
    content_type = request.headers.get("content-type", "").split(";", maxsplit=1)[0].lower()
    if content_type != "application/json":
        raise HTTPException(status_code=415, detail="Widget yalnızca JSON gönderebilir.")

    content_length = request.headers.get("content-length")
    if content_length:
        try:
            declared_length = int(content_length)
        except ValueError as error:
            raise HTTPException(status_code=400, detail="Content-Length geçersiz.") from error
        if declared_length < 0:
            raise HTTPException(status_code=400, detail="Content-Length geçersiz.")
        if declared_length > MAX_WIDGET_REQUEST_BYTES:
            raise HTTPException(status_code=413, detail="Widget isteği izin verilen boyutu aşıyor.")

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_WIDGET_REQUEST_BYTES:
            raise HTTPException(status_code=413, detail="Widget isteği izin verilen boyutu aşıyor.")
        body.extend(chunk)
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise HTTPException(status_code=400, detail="Widget isteği geçerli JSON olmalıdır.") from error
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="Widget isteği JSON nesnesi olmalıdır.")

    host_backend_url = os.getenv("HOST_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
    host_api_key = os.getenv("HOST_API_KEY")
    if not host_api_key:
        raise HTTPException(status_code=503, detail="Host API anahtarı yapılandırılmamış.")

    try:
        client = getattr(request.app.state, "http_client", None)
        if client is None:
            async with httpx.AsyncClient(timeout=25.0) as temporary_client:
                upstream_response = await temporary_client.post(
                    f"{host_backend_url}/widget/query",
                    json=payload,
                    headers={"X-API-Key": host_api_key},
                )
        else:
            upstream_response = await client.post(
                f"{host_backend_url}/widget/query",
                json=payload,
                headers={"X-API-Key": host_api_key},
                timeout=25.0,
            )
    except httpx.TimeoutException as error:
        logger.error("Host backend widget isteği zaman aşımına uğradı.")
        raise HTTPException(status_code=504, detail="Öneri servisi yanıt vermedi.") from error
    except httpx.RequestError as error:
        logger.error("Host backend bağlantı hatası: %s", type(error).__name__)
        raise HTTPException(status_code=502, detail="Öneri servisine bağlanılamadı.") from error

    response_headers = {}
    response_content_type = upstream_response.headers.get("content-type")
    if response_content_type:
        response_headers["content-type"] = response_content_type
    return Response(
        content=upstream_response.content,
        status_code=upstream_response.status_code,
        headers=response_headers,
    )


@app.post("/api/v1/host-carts/checkout", tags=["host carts"])
async def checkout_host_cart(checkout: CheckoutCartRequest, request: Request) -> Response:
    host_backend_url = os.getenv("HOST_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
    host_api_key = os.getenv("HOST_API_KEY")
    if not host_api_key:
        raise HTTPException(status_code=503, detail="Host API anahtarı yapılandırılmamış.")

    try:
        client = getattr(request.app.state, "http_client", None)
        if client is None:
            async with httpx.AsyncClient(timeout=35.0) as temporary_client:
                upstream_response = await temporary_client.post(
                    f"{host_backend_url}/api/v1/carts/checkout",
                    json=checkout.model_dump(mode="json"),
                    headers={"X-API-Key": host_api_key},
                )
        else:
            upstream_response = await client.post(
                f"{host_backend_url}/api/v1/carts/checkout",
                json=checkout.model_dump(mode="json"),
                headers={"X-API-Key": host_api_key},
                timeout=35.0,
            )
    except httpx.TimeoutException as error:
        logger.error("Host backend sepet onayı zaman aşımına uğradı.")
        raise HTTPException(
            status_code=504,
            detail="Sepet onayının sonucu doğrulanamadı. Aynı işlem anahtarıyla yeniden deneyin.",
        ) from error
    except httpx.RequestError as error:
        logger.error("Host backend sepet bağlantı hatası: %s", type(error).__name__)
        raise HTTPException(status_code=502, detail="Sepet onay servisine bağlanılamadı.") from error

    response_headers = {}
    response_content_type = upstream_response.headers.get("content-type")
    if response_content_type:
        response_headers["content-type"] = response_content_type
    return Response(
        content=upstream_response.content,
        status_code=upstream_response.status_code,
        headers=response_headers,
    )


@app.get(
    "/api/v1/products/{sku}/alternatives",
    response_model=list[ProductRead],
    tags=["products"],
)
def get_alternatives(
    sku: str,
    limit: int = Query(default=10, ge=1, le=50),
    session: Session = Depends(get_session),
) -> list[ProductRead]:
    product = session.scalar(select(Product).where(Product.sku == sku))
    if product is None:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı.")
    statement = product_query().where(
        Product.category_id == product.category_id,
        Product.id != product.id,
    )
    return read_products(statement.limit(limit), session)


app.mount(
    "/",
    StaticFiles(directory=Path(__file__).resolve().parents[1] / "static", html=True),
    name="storefront",
)
