import pytest
from fastapi.testclient import TestClient
from httpx2 import ASGITransport, AsyncClient

from usage_service.config import UsageApiSettings
from usage_service.main import create_app


@pytest.fixture
def settings() -> UsageApiSettings:
    """Hiçbir yere bağlanmayan ayarlar."""
    return _settings("postgresql+psycopg://yok@127.0.0.1:1/yok")


def _settings(database_url: str) -> UsageApiSettings:
    return UsageApiSettings.model_validate(
        {
            "USAGE_DATABASE_URL": database_url,
            "KEYCLOAK_URL": "http://127.0.0.1:1",
            "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
            "ACCOUNT_URL": "http://127.0.0.1:1",
            "CHAT_URL": "http://127.0.0.1:1",
            "MODEL_URL": "http://127.0.0.1:1",
            "BILLING_URL": "http://127.0.0.1:1",
            "USAGE_URL": "http://127.0.0.1:1",
            "MEDIA_JOBS_URL": "http://127.0.0.1:1",
            "LITELLM_URL": "http://127.0.0.1:1",
            "RABBITMQ_METRICS_URL": "http://127.0.0.1:1",
            "KEYCLOAK_HEALTH_URL": "http://127.0.0.1:1",
        }
    )


def test_health_veritabani_olmadan_da_ayakta_oldugunu_soyler(settings: UsageApiSettings) -> None:
    response = TestClient(create_app(settings)).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_veritabani_kapaliyken_503_doner(settings: UsageApiSettings) -> None:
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


def test_olmayan_adres_ortak_hata_bicimiyle_doner(settings: UsageApiSettings) -> None:
    response = TestClient(create_app(settings)).get("/yok")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "not_found"
