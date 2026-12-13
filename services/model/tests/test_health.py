import pytest
from fastapi.testclient import TestClient

from model_service.config import ModelApiSettings
from model_service.main import create_app


def test_health_veritabani_olmadan_da_ayakta_oldugunu_soyler(settings: ModelApiSettings) -> None:
    response = TestClient(create_app(settings)).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_olmayan_adres_ortak_hata_bicimiyle_doner(settings: ModelApiSettings) -> None:
    response = TestClient(create_app(settings)).get("/yok")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "not_found"


def test_ready_veritabanina_ve_redise_bakar(
    settings: ModelApiSettings, caplog: pytest.LogCaptureFixture
) -> None:
    response = TestClient(create_app(settings)).get("/ready")

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")
    unavailable = {record.__dict__.get("dependency") for record in caplog.records}
    assert {"database", "redis"} <= unavailable
