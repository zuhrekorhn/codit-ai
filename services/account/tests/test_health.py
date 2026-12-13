from fastapi.testclient import TestClient

from account_service.config import AccountApiSettings
from account_service.main import create_app


def test_health_veritabani_olmadan_da_ayakta_oldugunu_soyler(settings: AccountApiSettings) -> None:
    response = TestClient(create_app(settings)).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_olmayan_adres_ortak_hata_bicimiyle_doner(settings: AccountApiSettings) -> None:
    response = TestClient(create_app(settings)).get("/yok")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "not_found"


def test_ready_veritabani_kapaliyken_503_doner(settings: AccountApiSettings) -> None:
    response = TestClient(create_app(settings)).get("/ready")

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")
