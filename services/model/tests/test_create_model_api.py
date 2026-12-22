"""POST /v1/admin/models: gerçek uygulama ve PostgreSQL ile."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError

URL = "/v1/admin/models"
TOKEN_PRICE = {
    "input_per_mtok": 300_000_000,
    "output_per_mtok": 1_500_000_000,
    "cache_read_per_mtok": 30_000_000,
    "cache_write_per_mtok": None,
    "long_above_tokens": None,
    "long_input_per_mtok": None,
    "long_output_per_mtok": None,
    "long_cache_read_per_mtok": None,
    "long_cache_write_per_mtok": None,
    "web_search_per_call": None,
    "unit": None,
    "unit_price": None,
}
NO_PRICE: dict[str, Any] = dict.fromkeys(TOKEN_PRICE)
IMAGE_PRICE = NO_PRICE | {"unit": "image", "unit_price": 4_000_000}
TEXT = {
    "code": "claude-sonnet",
    "display_name": "Claude Sonnet",
    "provider": "anthropic",
    "gateway": "litellm",
    "gateway_model_name": "claude-sonnet",
    "kind": "text",
    "capabilities": ["vision", "tools"],
    "context_window": 200_000,
    "max_output_tokens": 8_192,
    "reasoning_effort": "low",
    "price": TOKEN_PRICE,
}
IMAGE = TEXT | {
    "code": "flux",
    "provider": "fal",
    "gateway": "fal",
    "gateway_model_name": "fal-ai/flux",
    "kind": "image",
    "context_window": None,
    "max_output_tokens": None,
    "reasoning_effort": None,
    "price": IMAGE_PRICE,
}
# OpenAI görseli LiteLLM'den geçiyor ve token başına ücretlendiriyor (#350).
IMAGE_TOKEN_PRICE = NO_PRICE | {"input_per_mtok": 500_000_000, "output_per_mtok": 3_000_000_000}
OPENAI_IMAGE = IMAGE | {
    "code": "gpt-image",
    "provider": "openai",
    "gateway": "litellm",
    "gateway_model_name": "openai/gpt-image-2.6-flare",
    "price": IMAGE_TOKEN_PRICE,
}


def _audit_logs(client: TestClient) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = client.get("/v1/admin/model/audit-logs").json()["items"]
    return items


def test_yeni_model_test_durumunda_ve_fiyatiyla_baslar(
    admin_client: TestClient, admin_id: uuid.UUID
) -> None:
    response = admin_client.post(URL, json=TEXT)

    assert response.status_code == 201
    body = response.json()
    sent = {name: body[name] for name in TEXT if name != "price"}
    assert sent == {name: value for name, value in TEXT.items() if name != "price"}
    assert (body["status"], body["activated_at"], body["used_in_rules"]) == ("test", None, [])
    price = body["current_price"]
    assert {name: price[name] for name in TOKEN_PRICE} == TOKEN_PRICE
    assert (price["state"], price["created_by"]) == ("current", str(admin_id))
    # Fiyat modelin eklendiği anda başlar.
    assert price["valid_from"] == body["created_at"]
    assert admin_client.get(f"{URL}/{body['id']}").json() == body


def test_dusunme_ayari_gonderilmezse_bos_kalir(admin_client: TestClient) -> None:
    body = {name: value for name, value in TEXT.items() if name != "reasoning_effort"}

    response = admin_client.post(URL, json=body)

    assert (response.status_code, response.json()["reasoning_effort"]) == (201, None)


def test_gorsel_modeli_birim_fiyatiyla_eklenir(admin_client: TestClient) -> None:
    body = admin_client.post(URL, json=IMAGE).json()

    assert (body["kind"], body["context_window"]) == ("image", None)
    assert body["current_price"]["unit_price"] == 4_000_000


def test_litellm_gorsel_modeli_token_fiyatiyla_eklenir(admin_client: TestClient) -> None:
    response = admin_client.post(URL, json=OPENAI_IMAGE)

    assert response.status_code == 201
    price = response.json()["current_price"]
    assert {name: price[name] for name in IMAGE_TOKEN_PRICE} == IMAGE_TOKEN_PRICE


def test_ekleme_denetim_kaydina_yazilir(admin_client: TestClient, admin_id: uuid.UUID) -> None:
    model_id = admin_client.post(URL, json=TEXT).json()["id"]

    (log,) = _audit_logs(admin_client)

    assert (log["action"], log["target_type"], log["target_id"]) == (
        "model.created",
        "model",
        model_id,
    )
    assert (log["actor_user_id"], log["actor_roles"]) == (str(admin_id), ["admin", "user"])
    assert log["before"] is None
    assert log["after"] == TEXT | {"status": "test"}


def test_denetim_kaydi_yazilamazsa_model_de_eklenmez(
    admin_client: TestClient, empty_database_url: str
) -> None:
    engine = create_engine(empty_database_url)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE tbl_audit_logs"))
    engine.dispose()

    with pytest.raises(ProgrammingError):
        admin_client.post(URL, json=TEXT)

    assert admin_client.get(URL).json()["items"] == []


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"gateway_model_name": "baska-ad"}, "model_code_taken"),
        ({"code": "baska-kod"}, "gateway_model_taken"),
    ],
)
def test_ayni_model_ikinci_kez_eklenemez(
    admin_client: TestClient, changes: dict[str, str], code: str
) -> None:
    admin_client.post(URL, json=TEXT)

    response = admin_client.post(URL, json=TEXT | changes)

    assert (response.status_code, response.json()["code"]) == (409, code)
    assert len(admin_client.get(URL).json()["items"]) == 1
    assert len(_audit_logs(admin_client)) == 1


def test_ayni_anda_gelen_iki_istekten_biri_eklenir(admin_client: TestClient) -> None:
    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(lambda _: admin_client.post(URL, json=TEXT), range(2)))

    assert sorted(answer.status_code for answer in answers) == [201, 409]


@pytest.mark.parametrize(
    ("body", "price"),
    [
        (TEXT, IMAGE_PRICE),
        (IMAGE, TOKEN_PRICE),
        (IMAGE, IMAGE_PRICE | {"unit": "video_second"}),
        (IMAGE | {"kind": "video"}, IMAGE_PRICE),
        # Fiyatın türünü geçit belirler: LiteLLM'deki görsel token, fal'daki birim fiyatı alır.
        (OPENAI_IMAGE, IMAGE_PRICE),
        (IMAGE, IMAGE_TOKEN_PRICE),
        # Görselin token fiyatında önbellek ve uzun giriş fiyatı olmaz.
        (OPENAI_IMAGE, IMAGE_TOKEN_PRICE | {"cache_read_per_mtok": 1}),
        (OPENAI_IMAGE, IMAGE_TOKEN_PRICE | {"cache_write_per_mtok": 1}),
        (
            OPENAI_IMAGE,
            IMAGE_TOKEN_PRICE
            | {"long_above_tokens": 1000, "long_input_per_mtok": 1, "long_output_per_mtok": 1},
        ),
    ],
)
def test_fiyat_modelin_turune_uymali(
    admin_client: TestClient, body: dict[str, Any], price: dict[str, Any]
) -> None:
    response = admin_client.post(URL, json=body | {"price": price})

    assert (response.status_code, response.json()["code"]) == (422, "kind_mismatch")


@pytest.mark.parametrize(
    ("body", "field"),
    [
        (TEXT | {"code": "Claude Sonnet"}, "code"),
        (TEXT | {"code": "a" * 65}, "code"),
        (TEXT | {"display_name": "  "}, "display_name"),
        (TEXT | {"display_name": "a" * 101}, "display_name"),
        # PostgreSQL bu karakteri yazıda saklayamaz.
        (TEXT | {"display_name": "a\x00b"}, "display_name"),
        (TEXT | {"gateway_model_name": ""}, "gateway_model_name"),
        (TEXT | {"capabilities": ["vision", "vision"]}, "capabilities"),
        # Arama fiyatı girilmeden arama açılamaz.
        (TEXT | {"capabilities": ["web_search"]}, "capabilities"),
        (TEXT | {"gateway": "fal"}, "gateway"),
        (IMAGE | {"gateway": "litellm"}, "gateway"),
        (TEXT | {"context_window": None}, "context_window"),
        (IMAGE | {"context_window": 1000}, "context_window"),
        (TEXT | {"context_window": 2**31}, "context_window"),
        (TEXT | {"max_output_tokens": None}, "max_output_tokens"),
        (IMAGE | {"max_output_tokens": 1000}, "max_output_tokens"),
        (TEXT | {"max_output_tokens": 0}, "max_output_tokens"),
        (TEXT | {"max_output_tokens": 200_000}, "max_output_tokens"),
        (TEXT | {"reasoning_effort": "high"}, "reasoning_effort"),
        (TEXT | {"reasoning_effort": ""}, "reasoning_effort"),
        (IMAGE | {"reasoning_effort": "none"}, "reasoning_effort"),
        (TEXT | {"price": NO_PRICE}, "price"),
        (TEXT | {"price": TOKEN_PRICE | {"unit": "image", "unit_price": 1}}, "price"),
        (TEXT | {"price": TOKEN_PRICE | {"output_per_mtok": None}}, "price"),
        (IMAGE | {"price": IMAGE_PRICE | {"cache_read_per_mtok": 1}}, "price"),
        (TEXT | {"price": TOKEN_PRICE | {"input_per_mtok": -1}}, "price.input_per_mtok"),
        (TEXT | {"price": TOKEN_PRICE | {"input_per_mtok": 1.0}}, "price.input_per_mtok"),
        (TEXT | {"price": TOKEN_PRICE | {"input_per_mtok": 2**63}}, "price.input_per_mtok"),
    ],
)
def test_gecersiz_alan_adiyla_bildirilir(
    admin_client: TestClient, body: dict[str, Any], field: str
) -> None:
    response = admin_client.post(URL, json=body)

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
    assert [error["field"] for error in response.json()["errors"]] == [field]


def test_yazilarin_kenarindaki_bosluk_atilir(admin_client: TestClient) -> None:
    body = admin_client.post(URL, json=TEXT | {"gateway_model_name": " claude-sonnet "}).json()

    assert body["gateway_model_name"] == "claude-sonnet"
