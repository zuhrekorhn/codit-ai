from fastapi.testclient import TestClient

from account_service.main import app


def test_health_ayakta_oldugunu_soyler() -> None:
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_olmayan_adres_ortak_hata_bicimiyle_doner() -> None:
    client = TestClient(app)

    response = client.get("/yok")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "not_found"
