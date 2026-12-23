import pytest
from fastapi.testclient import TestClient
from httpx2 import ASGITransport, AsyncClient

from media_jobs_service.config import MediaJobsApiSettings
from media_jobs_service.main import create_app


@pytest.fixture
def settings() -> MediaJobsApiSettings:
    """Hiçbir yere bağlanmayan ayarlar."""
    return _settings("postgresql+psycopg://yok@127.0.0.1:1/yok")


def _settings(database_url: str) -> MediaJobsApiSettings:
    return MediaJobsApiSettings.model_validate(
        {
            "MEDIA_JOBS_DATABASE_URL": database_url,
            "KEYCLOAK_URL": "http://127.0.0.1:1",
            "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
            "KEYCLOAK_MEDIA_JOBS_CLIENT_SECRET": "yok",
            "MODEL_URL": "http://127.0.0.1:1",
            "BILLING_URL": "http://127.0.0.1:1",
            "MEDIA_JOBS_STORAGE_ENDPOINT": "http://127.0.0.1:1",
            "MEDIA_JOBS_STORAGE_ACCESS_KEY": "yok",
            "MEDIA_JOBS_STORAGE_SECRET_KEY": "yok",
            "REQUIRED_CONSENTS": "terms:v1",
            "MEDIA_JOBS_MASTER_KEYS": "mk1=" + "A" * 43 + "=",
            "LITELLM_URL": "http://litellm",
            "LITELLM_MEDIA_JOBS_KEY": "sk-yok",
        }
    )


def test_health_veritabani_olmadan_da_ayakta_oldugunu_soyler(
    settings: MediaJobsApiSettings,
) -> None:
    response = TestClient(create_app(settings)).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_veritabani_kapaliyken_503_doner(settings: MediaJobsApiSettings) -> None:
    response = TestClient(create_app(settings)).get("/ready")

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")


@pytest.mark.anyio
async def test_ready_veritabanina_ulasinca_hazir_der(empty_database_url: str) -> None:
    app = create_app(_settings(empty_database_url))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://media-jobs") as client,
    ):
        response = await client.get("/ready")

    assert response.status_code == 200


def test_olmayan_adres_ortak_hata_bicimiyle_doner(settings: MediaJobsApiSettings) -> None:
    response = TestClient(create_app(settings)).get("/yok")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "not_found"


def test_gecitten_gelen_tokensiz_dosya_istegi_ortak_hatayla_doner(
    settings: MediaJobsApiSettings,
) -> None:
    # Traefik bu yolu media-jobs'a yönlendiriyor (tests/infra/test_traefik_routes.py).
    # Cevap çıplak bir hata sayfası değil, 401 problem+json olmalı.
    response = TestClient(create_app(settings)).get(
        "/v1/workspaces/018f0000-0000-7000-8000-000000000002/files/"
        "018f0000-0000-7000-8000-000000000003/content"
    )

    assert response.status_code == 401
    assert response.headers["content-type"] == "application/problem+json"
