"""Smoke test — /health luôn 200 (không phụ thuộc DB/Bedrock)."""

from fastapi.testclient import TestClient

from app.main import app


def test_health_ok():
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_api_ping():
    client = TestClient(app)
    resp = client.get("/api/v1/ping")
    assert resp.status_code == 200
