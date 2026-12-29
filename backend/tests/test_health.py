"""Health checks, allowed browser origins and what production requires."""

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy.ext.asyncio import create_async_engine

from app.config.auth import AuthSettings
from app.config.graph import GraphSettings
from app.config.queue import QueueSettings
from app.config.settings import Settings
from app.core.resources import Resources
from app.main import create_app


def test_health_reports_running_service(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "PlantOps AI",
        "version": "0.9.0",
        "environment": "test",
    }


def test_health_is_only_available_under_version_prefix(client: TestClient) -> None:
    assert client.get("/health").status_code == 404


def test_ready_when_all_services_answer(client: TestClient) -> None:
    response = client.get("/api/v1/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "services": {"postgres": "ok", "qdrant": "ok"}}


def test_not_ready_without_the_database(settings: Settings, resources: Resources) -> None:
    broken = create_async_engine("postgresql+asyncpg://nobody:x@127.0.0.1:9/none")
    app = create_app(settings, Resources(**{**vars(resources), "engine": broken}))

    with TestClient(app) as client:
        response = client.get("/api/v1/ready")

        assert response.status_code == 503
        assert response.json()["status"] == "not_ready"
        assert response.json()["services"]["postgres"] == "unavailable"
        # The process itself is fine, so nobody should restart it.
        assert client.get("/api/v1/health").status_code == 200


def test_questions_work_without_redis(settings: Settings, resources: Resources) -> None:
    changes = {"queue": QueueSettings(mode="celery"), "redis_url": "redis://127.0.0.1:9/0"}

    with TestClient(create_app(settings.model_copy(update=changes), resources)) as client:
        response = client.get("/api/v1/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "degraded"
    assert response.json()["services"]["redis"] == "unavailable"


def test_production_does_not_start_without_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("POSTGRES_PASSWORD", "NEO4J_PASSWORD", "PLANTOPS_AUTH__JWT_SECRET"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, environment="production")

    for name in ("POSTGRES_PASSWORD", "NEO4J_PASSWORD", "PLANTOPS_AUTH__JWT_SECRET"):
        assert name in str(error.value)


def test_production_hides_the_api_documentation(client: TestClient) -> None:
    production = Settings(
        _env_file=None,
        environment="production",
        postgres_password=SecretStr("x"),
        auth=AuthSettings(jwt_secret=SecretStr("only-for-tests-" * 3)),
        graph=GraphSettings(enabled=False),
    )

    assert client.get("/docs").status_code == client.get("/openapi.json").status_code == 200
    # Without "with", nothing is started or connected.
    hidden = TestClient(create_app(production))
    assert hidden.get("/docs").status_code == hidden.get("/openapi.json").status_code == 404


def test_angular_origin_is_allowed(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"Origin": "http://localhost:4200"})

    assert response.headers["access-control-allow-origin"] == "http://localhost:4200"


def test_unknown_origin_is_not_allowed(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"Origin": "http://evil.example"})

    assert "access-control-allow-origin" not in response.headers
