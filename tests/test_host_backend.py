import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from host_backend.main import app


class FakeUpstreamResponse:
    content = b'{"answer":"ok"}'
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

    async def post(self, url: str, json: dict, headers: dict) -> FakeUpstreamResponse:
        self.calls.append({"url": url, "json": json, "headers": headers})
        return FakeUpstreamResponse()


class HostBackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        FakeAsyncClient.calls.clear()
        self.environment = patch.dict(
            os.environ,
            {
                "HOST_API_KEY": "test-host-key",
                "IKWIW_API_URL": "https://upstream.example/widget",
                "IKWIW_API_KEY": "test-upstream-key",
            },
            clear=False,
        )
        self.environment.start()
        self.upstream = patch("host_backend.main.httpx.AsyncClient", FakeAsyncClient)
        self.upstream.start()

    def tearDown(self) -> None:
        self.upstream.stop()
        self.environment.stop()

    def test_api_key_is_required(self) -> None:
        response = self.client.post("/widget/query", json={"query": "süt"})
        self.assertEqual(response.status_code, 401)

        invalid = self.client.post(
            "/widget/query",
            json={"query": "süt"},
            headers={"X-API-Key": "wrong-key"},
        )
        self.assertEqual(invalid.status_code, 401)

    def test_widget_payload_is_forwarded_and_upstream_response_returned(self) -> None:
        payload = {"query": "süt", "locale": "tr-TR"}
        response = self.client.post(
            "/widget/query",
            json=payload,
            headers={"X-API-Key": "test-host-key"},
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json(), {"answer": "ok"})
        self.assertEqual(FakeAsyncClient.calls, [{
            "url": "https://upstream.example/widget",
            "json": payload,
            "headers": {"Authorization": "Bearer test-upstream-key"},
        }])

    def test_invalid_json_is_rejected(self) -> None:
        response = self.client.post(
            "/widget/query",
            content=b"{invalid",
            headers={
                "X-API-Key": "test-host-key",
                "Content-Type": "application/json",
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(FakeAsyncClient.calls, [])

    def test_oversized_widget_payload_is_rejected_before_forwarding(self) -> None:
        response = self.client.post(
            "/widget/query",
            content=b"x" * 1_000_001,
            headers={
                "X-API-Key": "test-host-key",
                "Content-Type": "application/json",
            },
        )
        self.assertEqual(response.status_code, 413)
        self.assertEqual(FakeAsyncClient.calls, [])

    def test_upstream_configuration_is_required(self) -> None:
        with patch.dict(
            os.environ,
            {"HOST_API_KEY": "test-host-key", "IKWIW_API_URL": "", "IKWIW_API_KEY": ""},
        ):
            response = self.client.post(
                "/widget/query",
                json={"query": "süt"},
                headers={"X-API-Key": "test-host-key"},
            )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(FakeAsyncClient.calls, [])


if __name__ == "__main__":
    unittest.main()
