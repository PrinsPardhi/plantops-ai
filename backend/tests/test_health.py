from fastapi.testclient import TestClient


def test_health_reports_running_service(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "PlantOps AI",
        "version": "0.3.0",
        "environment": "test",
    }


def test_health_is_only_available_under_version_prefix(client: TestClient) -> None:
    assert client.get("/health").status_code == 404


def test_angular_origin_is_allowed(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"Origin": "http://localhost:4200"})

    assert response.headers["access-control-allow-origin"] == "http://localhost:4200"


def test_unknown_origin_is_not_allowed(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"Origin": "http://evil.example"})

    assert "access-control-allow-origin" not in response.headers
