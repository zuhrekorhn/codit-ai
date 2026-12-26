"""/v1/admin/models uçları: gerçek uygulama ve PostgreSQL ile.

Yalnızca token'ın imza kontrolü taklit edilir.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert, update

from model_service.adapters.tables import model_image_options, model_prices, models, routing_rules
from model_service.seed import FAKE_MODEL_ID, FAKE_PRICE_ID, SYSTEM_USER_ID

URL = "/v1/admin/models"
OPENAI_IMAGE: dict[str, Any] = {
    "code": "gpt-image",
    "display_name": "GPT Image",
    "provider": "openai",
    "gateway": "litellm",
    "gateway_model_name": "openai/gpt-image-2.6-flare",
    "kind": "image",
    "capabilities": [],
    "context_window": None,
    "max_output_tokens": None,
    "reasoning_effort": None,
    "price": {
        "input_per_mtok": 500_000_000,
        "output_per_mtok": 3_000_000_000,
        "cache_read_per_mtok": None,
        "cache_write_per_mtok": None,
        "unit": None,
        "unit_price": None,
    },
}


def _execute(url: str, *statements: Any) -> None:
    engine = create_engine(url)
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(statement)
    engine.dispose()


def _price(valid_from: datetime, amount: int) -> dict[str, Any]:
    return {
        "id": uuid.uuid4(),
        "model_id": FAKE_MODEL_ID,
        "input_per_mtok": amount,
        "output_per_mtok": amount,
        "valid_from": valid_from,
        "created_by": SYSTEM_USER_ID,
    }


@pytest.mark.usefixtures("seeded")
def test_model_fiyati_ve_kurallariyla_okunur(admin_client: TestClient) -> None:
    response = admin_client.get(f"{URL}/{FAKE_MODEL_ID}")

    assert response.status_code == 200
    body = response.json()
    # Bu üç zamanı veritabanı verir, yalnızca dolu olduklarına bakılır.
    assert body.pop("created_at")
    assert body.pop("updated_at")
    assert body["current_price"].pop("created_at")
    assert body == {
        "id": str(FAKE_MODEL_ID),
        "code": "fake-chat",
        "display_name": "Örnek model",
        "provider": "fake",
        "gateway": "litellm",
        "gateway_model_name": "fake-chat",
        "kind": "text",
        "capabilities": [],
        "context_window": 128000,
        "max_output_tokens": 4096,
        "reasoning_effort": None,
        "thinking": None,
        "status": "active",
        "current_price": {
            "id": str(FAKE_PRICE_ID),
            "model_id": str(FAKE_MODEL_ID),
            "input_per_mtok": 300000000,
            "output_per_mtok": 1500000000,
            "cache_read_per_mtok": None,
            "cache_write_per_mtok": None,
            "long_above_tokens": None,
            "long_input_per_mtok": None,
            "long_output_per_mtok": None,
            "long_cache_read_per_mtok": None,
            "long_cache_write_per_mtok": None,
            "web_search_per_call": None,
            "unit": None,
            "unit_price": None,
            "valid_from": "2026-12-01T00:00:00Z",
            "state": "current",
            "created_by": str(SYSTEM_USER_ID),
        },
        "used_in_rules": ["default", "trial"],
        "image_options": [],
        "activated_at": "2026-12-01T00:00:00Z",
        "deactivated_at": None,
        "closed_with_provider": False,
    }


@pytest.mark.usefixtures("seeded")
def test_baslamis_fiyatlarin_en_yenisi_doner(
    admin_client: TestClient, empty_database_url: str
) -> None:
    now = datetime.now(UTC)
    prices = [_price(now - timedelta(hours=1), 7), _price(now + timedelta(hours=1), 9)]
    _execute(empty_database_url, insert(model_prices).values(prices))

    price = admin_client.get(f"{URL}/{FAKE_MODEL_ID}").json()["current_price"]

    assert (price["input_per_mtok"], price["state"]) == (7, "current")


@pytest.mark.usefixtures("seeded")
def test_yedek_oldugu_kural_da_yazilir(admin_client: TestClient, empty_database_url: str) -> None:
    slow = next(m for m in admin_client.get(URL).json()["items"] if m["code"] == "fake-slow")
    assert slow["used_in_rules"] == []
    rule = update(routing_rules).where(routing_rules.c.task_type == "trial")
    _execute(empty_database_url, rule.values(fallback_model_id=uuid.UUID(slow["id"])))

    assert admin_client.get(f"{URL}/{slow['id']}").json()["used_in_rules"] == ["trial"]


def _image_option(model_id: uuid.UUID, aspect: str, quality: str, size: tuple[int, int]) -> Any:
    return insert(model_image_options).values(
        model_id=model_id,
        aspect=aspect,
        quality=quality,
        width=size[0],
        height=size[1],
        expected_output_tokens=1000,
        measured=quality == "low",
        updated_by=SYSTEM_USER_ID,
    )


def test_gorsel_modelinin_boyut_tablosu_oran_ve_kaliteye_gore_sirali_okunur(
    admin_client: TestClient, empty_database_url: str
) -> None:
    created = admin_client.post(URL, json=OPENAI_IMAGE)
    model_id = uuid.UUID(created.json()["id"])
    assert created.json()["image_options"] == []
    _execute(
        empty_database_url,
        _image_option(model_id, "portrait", "low", (1024, 1536)),
        _image_option(model_id, "square", "medium", (1024, 1024)),
        _image_option(model_id, "square", "low", (1024, 1024)),
    )

    options = admin_client.get(f"{URL}/{model_id}").json()["image_options"]

    assert [(option["aspect"], option["quality"]) for option in options] == [
        ("square", "low"),
        ("square", "medium"),
        ("portrait", "low"),
    ]
    assert options[2] == {
        "aspect": "portrait",
        "quality": "low",
        "width": 1024,
        "height": 1536,
        "expected_output_tokens": 1000,
        "measured": True,
    }
    listed = next(
        item for item in admin_client.get(URL).json()["items"] if item["id"] == str(model_id)
    )
    assert listed["image_options"] == options


@pytest.mark.usefixtures("seeded")
def test_liste_her_durumdaki_modeli_koda_gore_sirali_doner(
    admin_client: TestClient, empty_database_url: str
) -> None:
    _execute(
        empty_database_url,
        update(models).where(models.c.code == "fake-cut").values(status="test"),
        update(models)
        .where(models.c.code == "fake-slow")
        .values(status="inactive", deactivated_at=datetime.now(UTC)),
    )

    items = admin_client.get(URL).json()["items"]

    assert [(item["code"], item["status"]) for item in items] == [
        ("fake-busy-pair", "active"),
        ("fake-chat", "active"),
        ("fake-cut", "test"),
        ("fake-detailed", "active"),
        ("fake-down-pair", "active"),
        ("fake-error", "active"),
        ("fake-image", "active"),
        ("fake-image-busy", "active"),
        ("fake-image-cut", "active"),
        ("fake-image-error", "active"),
        ("fake-image-hang", "active"),
        ("fake-image-no-usage", "active"),
        ("fake-image-reject", "active"),
        ("fake-image-slow", "active"),
        ("fake-slow", "inactive"),
    ]


@pytest.mark.usefixtures("seeded")
def test_liste_suzulur(admin_client: TestClient, empty_database_url: str) -> None:
    statement = update(models).where(models.c.code == "fake-cut").values(status="test")
    _execute(empty_database_url, statement)

    def codes(**params: str) -> list[str]:
        return [item["code"] for item in admin_client.get(URL, params=params).json()["items"]]

    assert codes(status="test") == ["fake-cut"]
    assert codes(status="test", kind="text") == ["fake-cut"]
    assert codes(kind="image") == [
        "fake-image",
        "fake-image-busy",
        "fake-image-cut",
        "fake-image-error",
        "fake-image-hang",
        "fake-image-no-usage",
        "fake-image-reject",
        "fake-image-slow",
    ]
    assert codes(kind="video") == []
    assert admin_client.get(URL, params={"status": "yok"}).status_code == 422


def test_olmayan_model_404_alir(admin_client: TestClient) -> None:
    response = admin_client.get(f"{URL}/{uuid.uuid4()}")

    assert (response.status_code, response.json()["code"]) == (404, "not_found")


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", URL),
        ("POST", URL),
        ("GET", f"{URL}/{FAKE_MODEL_ID}"),
        ("PATCH", f"{URL}/{FAKE_MODEL_ID}"),
        ("POST", f"{URL}/{FAKE_MODEL_ID}/activate"),
        ("POST", f"{URL}/{FAKE_MODEL_ID}/deactivate"),
        ("PUT", f"{URL}/{FAKE_MODEL_ID}/image-options"),
        ("POST", f"{URL}/{FAKE_MODEL_ID}/try"),
        ("GET", f"{URL}/{FAKE_MODEL_ID}/prices"),
        ("POST", f"{URL}/{FAKE_MODEL_ID}/prices"),
        ("DELETE", f"{URL}/{FAKE_MODEL_ID}/prices/{FAKE_PRICE_ID}"),
        ("GET", "/v1/admin/routing-rules"),
        ("DELETE", "/v1/admin/routing-rules/coding"),
        ("PUT", "/v1/admin/routing-rules/coding"),
    ],
)
def test_yalnizca_admin_girebilir(
    admin_client: TestClient, sign_in: Callable[[list[str]], None], method: str, path: str
) -> None:
    sign_in(["user", "moderator"])
    assert admin_client.request(method, path).status_code == 403

    del admin_client.headers["Authorization"]
    assert admin_client.request(method, path).status_code == 401
