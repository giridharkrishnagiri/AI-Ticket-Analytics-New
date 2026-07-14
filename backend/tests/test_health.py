from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_ping_returns_ok() -> None:
    response = client.get("/api/health/ping")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"]
    assert body["version"]
