"""/v1/models uçları: gerçek uygulama ve PostgreSQL ile."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, insert, update

from model_service.adapters.tables import models
from model_service.seed import FAKE_MODEL_ID

URL = "/v1/models"
# Kapalı modelin kapanma zamanı da yazılı olmalı, bunu veritabanı ister.
CLOSED = {"status": "inactive", "deactivated_at": datetime(2026, 12, 2, tzinfo=UTC)}


@pytest.fixture
def client(
    admin_client: TestClient, sign_in: Callable[[list[str]], None], seeded: None
) -> TestClient:
    """Yönetici olmayan, giriş yapmış bir kullanıcı."""
    sign_in(["user"])
    return admin_client


def _change(engine: Engine, model_id: uuid.UUID, **values: Any) -> None:
    with engine.begin() as connection:
        connection.execute(update(models).where(models.c.id == model_id).values(**values))


def _names(client: TestClient) -> list[str]:
    return [item["display_name"] for item in client.get(URL).json()["items"]]


def test_aktif_metin_modelleri_listelenir(client: TestClient) -> None:
    assert _names(client) == [
        "Bir hesabı dolu sahte model",
        "Örnek model",
        "Yarıda kesilen sahte model",
        "Ayrıntılı örnek model",
        "Bir hesabı çökmüş sahte model",
        "Hata veren sahte model",
        "Yavaş sahte model",
    ]


def test_model_yalnizca_kullanicinin_gorecegi_alanlari_tasir(client: TestClient) -> None:
    expected = {
        "id": str(FAKE_MODEL_ID),
        "code": "fake-chat",
        "display_name": "Örnek model",
        "provider": "fake",
        "kind": "text",
        "capabilities": [],
        "context_window": 128000,
        "can_see_images": False,
    }

    assert expected in client.get(URL).json()["items"]
    assert client.get(f"{URL}/{FAKE_MODEL_ID}").json() == expected


@pytest.mark.parametrize(
    ("provider", "capabilities", "can_see"),
    [
        ("openai", ["vision"], True),
        ("openai", ["tools"], False),
        # Görselin tutarını bu firmada ölçmedim.
        ("google", ["vision"], False),
    ],
)
def test_gorseli_yalnizca_tutari_olculmus_firmanin_modeli_okur(
    client: TestClient, engine: Engine, provider: str, capabilities: list[str], can_see: bool
) -> None:
    _change(engine, FAKE_MODEL_ID, provider=provider, capabilities=capabilities)

    assert client.get(f"{URL}/{FAKE_MODEL_ID}").json()["can_see_images"] is can_see


@pytest.mark.parametrize("values", [{"status": "test"}, CLOSED], ids=["test", "inactive"])
def test_aktif_olmayan_model_listede_yoktur(
    client: TestClient, engine: Engine, values: dict[str, Any]
) -> None:
    _change(engine, FAKE_MODEL_ID, **values)

    assert "Örnek model" not in _names(client)


def test_gorsel_modeli_listede_yoktur(client: TestClient, engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(
            insert(models).values(
                id=uuid.uuid4(),
                code="resim",
                display_name="Resim modeli",
                provider="fal",
                gateway="fal",
                gateway_model_name="resim",
                kind="image",
                capabilities=[],
                status="active",
            )
        )

    assert "Resim modeli" not in _names(client)


def test_kapatilan_modelin_adi_okunabilir(client: TestClient, engine: Engine) -> None:
    _change(engine, FAKE_MODEL_ID, **CLOSED)

    response = client.get(f"{URL}/{FAKE_MODEL_ID}")

    assert (response.status_code, response.json()["display_name"]) == (200, "Örnek model")


@pytest.mark.parametrize("values", [{"status": "test"}, CLOSED], ids=["test", "inactive"])
def test_hic_acilmamis_model_yok_sayilir(
    client: TestClient, engine: Engine, values: dict[str, Any]
) -> None:
    _change(engine, FAKE_MODEL_ID, **values, activated_at=None)

    response = client.get(f"{URL}/{FAKE_MODEL_ID}")

    assert (response.status_code, response.json()["code"]) == (404, "not_found")


def test_olmayan_model_404_doner(client: TestClient) -> None:
    assert client.get(f"{URL}/{uuid.uuid4()}").status_code == 404


@pytest.mark.parametrize("path", [URL, f"{URL}/{FAKE_MODEL_ID}"])
def test_giris_yapmadan_okunamaz(client: TestClient, path: str) -> None:
    del client.headers["Authorization"]

    assert client.get(path).status_code == 401
