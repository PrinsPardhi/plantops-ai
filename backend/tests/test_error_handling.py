import json
import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.exceptions import AppError
from app.core.logging import JsonFormatter


def test_app_error_uses_shared_format(app: FastAPI, client: TestClient) -> None:
    @app.get("/fail")
    async def fail() -> None:
        raise AppError("Pump not found", code="pump_not_found", status_code=404)

    response = client.get("/fail", headers={"X-Request-ID": "test-123"})

    assert response.status_code == 404
    assert response.json()["error"] == {
        "code": "pump_not_found",
        "message": "Pump not found",
        "request_id": "test-123",
        "fields": [],
    }


def test_unexpected_error_hides_details_and_keeps_cors(app: FastAPI, client: TestClient) -> None:
    @app.get("/crash")
    async def crash() -> None:
        raise RuntimeError("secret connection string")

    response = client.get("/crash", headers={"Origin": "http://localhost:4200"})

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "secret" not in response.text
    assert response.headers["access-control-allow-origin"] == "http://localhost:4200"


def test_validation_error_names_field_but_not_value(app: FastAPI, client: TestClient) -> None:
    @app.get("/items/{item_id}")
    async def read_item(item_id: int) -> int:
        return item_id

    response = client.get("/items/private-value")

    assert response.status_code == 422
    assert response.json()["error"]["fields"][0]["field"] == "path.item_id"
    assert "private-value" not in response.text


def test_unsafe_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "bad id {}"})

    assert response.headers["X-Request-ID"] != "bad id {}"


def test_logs_are_json_with_context() -> None:
    record = logging.LogRecord("test", logging.INFO, __file__, 1, "Hello %s", ("plant",), None)
    record.context = {"line": 4}

    entry = json.loads(JsonFormatter().format(record))

    assert entry["message"] == "Hello plant"
    assert entry["level"] == "INFO"
    assert entry["context"] == {"line": 4}
