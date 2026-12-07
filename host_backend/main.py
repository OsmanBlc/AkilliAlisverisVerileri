import hmac
import json
import logging
import os
from contextlib import asynccontextmanager
from typing import Annotated

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from host_backend.cart import router as cart_router

load_dotenv()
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
    title="Akıllı Alışveriş Host Backend",
    description="Widget isteklerini doğrular ve IKWIW SaaS'a iletir.",
    version="1.0.0",
    lifespan=lifespan,
)
app.include_router(cart_router)

allowed_origins = [
    origin.strip()
    for origin in os.getenv("WIDGET_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_methods=["POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key"],
)

MAX_WIDGET_REQUEST_BYTES = 1_000_000


def verify_api_key(
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> None:
    expected_key = os.getenv("HOST_API_KEY")
    if not expected_key:
        raise HTTPException(status_code=503, detail="Host API anahtarı yapılandırılmamış.")
    if x_api_key is None or not hmac.compare_digest(x_api_key, expected_key):
        raise HTTPException(status_code=401, detail="Geçersiz API anahtarı.")


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post(
    "/widget/query",
    tags=["widget"],
    dependencies=[Depends(verify_api_key)],
)
async def forward_widget_request(request: Request) -> Response:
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

    upstream_url = os.getenv("IKWIW_API_URL")
    upstream_key = os.getenv("IKWIW_API_KEY")
    if not upstream_url or not upstream_key:
        raise HTTPException(
            status_code=503,
            detail="IKWIW API URL'si ve anahtarı yapılandırılmalıdır.",
        )

    try:
        client = getattr(request.app.state, "http_client", None)
        if client is None:
            async with httpx.AsyncClient(timeout=20.0) as temporary_client:
                upstream_response = await temporary_client.post(
                    upstream_url,
                    json=payload,
                    headers={"Authorization": f"Bearer {upstream_key}"},
                )
        else:
            upstream_response = await client.post(
                upstream_url,
                json=payload,
                headers={"Authorization": f"Bearer {upstream_key}"},
                timeout=20.0,
            )
    except httpx.TimeoutException as error:
        logger.error("IKWIW isteği zaman aşımına uğradı.")
        raise HTTPException(status_code=504, detail="IKWIW API yanıt vermedi.") from error
    except httpx.RequestError as error:
        logger.error("IKWIW bağlantı hatası: %s", type(error).__name__)
        raise HTTPException(status_code=502, detail="IKWIW API'ye bağlanılamadı.") from error

    response_headers = {}
    content_type = upstream_response.headers.get("content-type")
    if content_type:
        response_headers["content-type"] = content_type
    return Response(
        content=upstream_response.content,
        status_code=upstream_response.status_code,
        headers=response_headers,
    )
