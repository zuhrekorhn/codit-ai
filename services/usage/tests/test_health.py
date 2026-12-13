import pytest
from fastapi.testclient import TestClient
from httpx2 import ASGITransport, AsyncClient

from usage_service.config import UsageSettings
from usage_service.main import create_app


@pytest.fixture
def settings() -> UsageSettings:
    """Hiçbir yere bağlanmayan ayarlar."""
    return _settings("postgresql+psycopg://yok@127.0.0.1:1/yok")


def _settings(database_url: str) -> UsageSettings:
    return UsageSettings.model_validate({"USAGE_DATABASE_URL": database_url})


def test_health_veritabani_olmadan_da_ayakta_oldugunu_soyler(settings: UsageSettings) -> None:
    response = TestClient(create_app(settings)).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_veritabani_kapaliyken_503_doner(settings: UsageSettings) -> None:
    response = TestClient(create_app(settings)).get("/ready")

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")


@pytest.mark.anyio
async def test_ready_veritabanina_ulasinca_hazir_der(empty_database_url: str) -> None:
    app = create_app(_settings(empty_database_url))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://usage") as client,
    ):
        response = await client.get("/ready")

    assert response.status_code == 200


def test_olmayan_adres_ortak_hata_bicimiyle_doner(settings: UsageSettings) -> None:
    response = TestClient(create_app(settings)).get("/yok")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "not_found"
