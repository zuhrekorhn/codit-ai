"""Sağlayıcının modellerini birlikte kapatma ve açma uçları: gerçek uygulama ve PostgreSQL ile."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, func, update

from model_service.adapters.tables import model_image_options, models
from model_service.seed import FAKE_MODEL_ID

pytestmark = pytest.mark.usefixtures("seeded")
URL = "/v1/admin/providers/openai"
MODELS = "/v1/admin/models"


@pytest.fixture(autouse=True)
def openai_models(seeded: None, engine: Engine) -> None:
    """Hiçbir kuralda olmayan dört OpenAI modeli: ikisi açık, biri testte, biri zaten kapalı."""
    _set(engine, "fake-slow", provider="openai", status="active", deactivated_at=None)
    _set(engine, "fake-image-slow", provider="openai", status="active", deactivated_at=None)
    _set(engine, "fake-error", provider="openai", status="test", deactivated_at=None)
    _set(engine, "fake-cut", provider="openai", status="inactive", deactivated_at=func.now())


def _set(engine: Engine, code: str, **values: Any) -> None:
    with engine.begin() as connection:
        connection.execute(update(models).where(models.c.code == code).values(**values))


def _models(client: TestClient) -> dict[str, dict[str, Any]]:
    items = client.get(MODELS).json()["items"]
    return {item["code"]: item for item in items}


def _states(client: TestClient) -> dict[str, tuple[str, bool]]:
    return {
        code: (item["status"], item["closed_with_provider"])
        for code, item in _models(client).items()
        if item["provider"] == "openai"
    }


def _actions(client: TestClient) -> list[str]:
    items = client.get("/v1/admin/model/audit-logs").json()["items"]
    return [item["action"] for item in items]


def test_yalnizca_birlikte_kapatilanlar_yeniden_acilir(admin_client: TestClient) -> None:
    found = _models(admin_client)
    before = _states(admin_client)

    closed = admin_client.post(f"{URL}/deactivate")

    assert closed.status_code == 200, closed.text
    both = {found["fake-slow"]["id"], found["fake-image-slow"]["id"]}
    assert set(closed.json()["changed"]) == both
    assert _states(admin_client) == {
        "fake-slow": ("inactive", True),
        "fake-image-slow": ("inactive", True),
        "fake-error": ("test", False),
        "fake-cut": ("inactive", False),
    }
    assert _models(admin_client)["fake-chat"]["status"] == "active"

    opened = admin_client.post(f"{URL}/activate").json()

    assert (set(opened["changed"]), opened["skipped"]) == (both, [])
    assert _states(admin_client) == before
    assert _actions(admin_client) == ["model.activated"] * 2 + ["model.deactivated"] * 2


def test_kuralda_kullanilan_model_varsa_hicbiri_kapanmaz(
    admin_client: TestClient, engine: Engine
) -> None:
    _set(engine, "fake-chat", provider="openai")
    before = _states(admin_client)

    response = admin_client.post(f"{URL}/deactivate")

    assert (response.status_code, response.json()["code"]) == (409, "provider_in_use")
    assert response.json()["models"] == [
        {"model_id": str(FAKE_MODEL_ID), "used_in_rules": ["default", "trial"]}
    ]
    assert _states(admin_client) == before
    assert _actions(admin_client) == []


def test_tek_basina_kapatilan_ya_da_acilan_modelin_isareti_silinir(
    admin_client: TestClient,
) -> None:
    found = _models(admin_client)
    admin_client.post(f"{URL}/deactivate")
    admin_client.post(f"{MODELS}/{found['fake-slow']['id']}/activate")
    admin_client.post(f"{MODELS}/{found['fake-image-slow']['id']}/deactivate")

    assert _states(admin_client)["fake-slow"] == ("active", False)
    assert _states(admin_client)["fake-image-slow"] == ("inactive", False)
    assert admin_client.post(f"{URL}/activate").json() == {"changed": [], "skipped": []}


def test_acilamayan_gorsel_modeli_digerlerini_durdurmaz(
    admin_client: TestClient, engine: Engine
) -> None:
    found = _models(admin_client)
    admin_client.post(f"{URL}/deactivate")
    image_id = uuid.UUID(found["fake-image-slow"]["id"])
    with engine.begin() as connection:
        connection.execute(
            delete(model_image_options).where(
                model_image_options.c.model_id == image_id, model_image_options.c.aspect == "square"
            )
        )

    opened = admin_client.post(f"{URL}/activate").json()

    assert opened == {"changed": [found["fake-slow"]["id"]], "skipped": [str(image_id)]}
    # İşareti kalır, tablo tamamlanınca yeniden denenebilir.
    assert _states(admin_client)["fake-image-slow"] == ("inactive", True)


def test_ikinci_kapatma_bir_sey_degistirmez(admin_client: TestClient) -> None:
    admin_client.post(f"{URL}/deactivate")

    assert admin_client.post(f"{URL}/deactivate").json() == {"changed": [], "skipped": []}
    assert _states(admin_client)["fake-slow"] == ("inactive", True)


def test_bilinmeyen_saglayici_reddedilir(admin_client: TestClient) -> None:
    assert admin_client.post("/v1/admin/providers/baska/deactivate").status_code == 422
