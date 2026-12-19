import pytest
from fastapi.testclient import TestClient
from httpx2 import ASGITransport, AsyncClient

from billing_service.config import BillingApiSettings
from billing_service.main import create_app


@pytest.fixture
def settings() -> BillingApiSettings:
    """Hiçbir yere bağlanmayan ayarlar."""
    return _settings("postgresql+psycopg://yok@127.0.0.1:1/yok")


def _settings(database_url: str) -> BillingApiSettings:
    return BillingApiSettings.model_validate(
        {
            "BILLING_DATABASE_URL": database_url,
            "KEYCLOAK_URL": "http://127.0.0.1:1",
            "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
        }
    )


def test_health_veritabani_olmadan_da_ayakta_oldugunu_soyler(settings: BillingApiSettings) -> None:
    response = TestClient(create_app(settings)).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_veritabani_kapaliyken_503_doner(settings: BillingApiSettings) -> None:
    response = TestClient(create_app(settings)).get("/ready")

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")


@pytest.mark.anyio
async def test_ready_veritabanina_ulasinca_hazir_der(empty_database_url: str) -> None:
    app = create_app(_settings(empty_database_url))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://billing") as client,
    ):
        response = await client.get("/ready")

    assert response.status_code == 200


def test_olmayan_adres_ortak_hata_bicimiyle_doner(settings: BillingApiSettings) -> None:
    response = TestClient(create_app(settings)).get("/yok")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "not_found"
