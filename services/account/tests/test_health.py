from fastapi.testclient import TestClient

from account_service.main import app


def test_health_ayakta_oldugunu_soyler() -> None:
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
