"""Fiyat geçmişi, yeni fiyat ve fiyat silme uçları: gerçek uygulama ve PostgreSQL ile."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, insert, text, update
from sqlalchemy.exc import ProgrammingError

from model_service.adapters.tables import model_prices, models
from model_service.seed import FAKE_MODEL_ID, FAKE_PRICE_ID, SYSTEM_USER_ID

pytestmark = pytest.mark.usefixtures("seeded")
MODELS = "/v1/admin/models"
URL = f"{MODELS}/{FAKE_MODEL_ID}/prices"
TOKEN_PRICE = {
    "input_per_mtok": 200_000_000,
    "output_per_mtok": 1_000_000_000,
    "cache_read_per_mtok": 20_000_000,
    "cache_write_per_mtok": None,
    "long_above_tokens": 272_000,
    "long_input_per_mtok": 400_000_000,
    "long_output_per_mtok": 1_500_000_000,
    "long_cache_read_per_mtok": 40_000_000,
    "long_cache_write_per_mtok": None,
    "web_search_per_call": 1_000_000,
    "unit": None,
    "unit_price": None,
}
IMAGE_PRICE: dict[str, Any] = dict.fromkeys(TOKEN_PRICE) | {"unit": "image", "unit_price": 5}
IMAGE_TOKEN_PRICE: dict[str, Any] = dict.fromkeys(TOKEN_PRICE) | {
    "input_per_mtok": 500_000_000,
    "output_per_mtok": 3_000_000_000,
}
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
    "price": IMAGE_TOKEN_PRICE,
}


def _in(**delta: int) -> str:
    return (datetime.now(UTC) + timedelta(**delta)).isoformat()


def _code(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def _prices(client: TestClient) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = client.get(URL).json()["items"]
    return items


def _audit_logs(client: TestClient) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = client.get("/v1/admin/model/audit-logs").json()["items"]
    return items


# Liste


def test_fiyat_gecmisi_en_yeniden_eskiye_durumuyla_doner(
    admin_client: TestClient, empty_database_url: str
) -> None:
    now = datetime.now(UTC)
    starts = {7: now - timedelta(hours=1), 9: now + timedelta(days=2), 8: now + timedelta(days=1)}
    engine = create_engine(empty_database_url)
    with engine.begin() as connection:
        for amount, valid_from in starts.items():
            connection.execute(
                insert(model_prices).values(
                    id=uuid.uuid4(),
                    model_id=FAKE_MODEL_ID,
                    input_per_mtok=amount,
                    output_per_mtok=amount,
                    valid_from=valid_from,
                    created_by=SYSTEM_USER_ID,
                )
            )
    engine.dispose()

    assert [(price["input_per_mtok"], price["state"]) for price in _prices(admin_client)] == [
        (9, "scheduled"),
        (8, "scheduled"),
        (7, "current"),
        (300_000_000, "past"),
    ]


def test_baska_modelin_fiyati_listeye_girmez(admin_client: TestClient) -> None:
    assert [price["id"] for price in _prices(admin_client)] == [str(FAKE_PRICE_ID)]


def test_olmayan_model_404_alir(admin_client: TestClient) -> None:
    missing = f"{MODELS}/{uuid.uuid4()}/prices"

    assert _code(admin_client.get(missing)) == (404, "not_found")
    assert _code(admin_client.post(missing, json=TOKEN_PRICE)) == (404, "not_found")


# Ekleme


def test_planlanan_fiyat_eklenir_ve_su_anki_fiyat_degismez(
    admin_client: TestClient, admin_id: uuid.UUID
) -> None:
    before = _prices(admin_client)
    # Aynı an başka bir saat diliminde yazılabilir.
    sent = TOKEN_PRICE | {"valid_from": "2099-12-31T23:00:00+03:00"}

    response = admin_client.post(URL, json=sent)

    assert response.status_code == 201
    body = response.json()
    assert {name: body[name] for name in TOKEN_PRICE} == TOKEN_PRICE
    assert datetime.fromisoformat(body["valid_from"]) == datetime(2099, 12, 31, 20, tzinfo=UTC)
    assert (body["model_id"], body["state"]) == (str(FAKE_MODEL_ID), "scheduled")
    assert body["created_by"] == str(admin_id)
    assert _prices(admin_client) == [body, *before]


def test_baslangic_gonderilmezse_fiyat_bir_dakika_sonra_baslar(admin_client: TestClient) -> None:
    earliest = datetime.now(UTC) + timedelta(minutes=1)
    body = admin_client.post(URL, json=TOKEN_PRICE).json()
    latest = datetime.now(UTC) + timedelta(minutes=1)

    assert earliest <= datetime.fromisoformat(body["valid_from"]) <= latest
    assert body["state"] == "scheduled"


@pytest.mark.parametrize("delta", [{"days": -1}, {"seconds": 0}, {"seconds": 50}])
def test_fiyat_bir_dakikadan_once_baslayamaz(
    admin_client: TestClient, delta: dict[str, int]
) -> None:
    response = admin_client.post(URL, json=TOKEN_PRICE | {"valid_from": _in(**delta)})

    assert _code(response) == (422, "valid_from_in_past")
    assert len(_prices(admin_client)) == 1


@pytest.mark.parametrize(
    "valid_from",
    [
        None,
        "yarin",
        # Saat dilimi yok.
        "2027-01-01T00:00:00",
        "2027-01-01",
        # Pydantic sayıyı 1970'ten beri geçen saniye sayar, sözleşme tarih ister.
        1_900_000_000,
        "1900000000",
        "2100-01-01T00:00:00Z",
        # UTC'de 10000 yılına düşer. PostgreSQL saklar ama Python okuyamaz.
        "9999-12-31T23:59:59-14:00",
    ],
)
def test_gecersiz_baslangic_reddedilir(admin_client: TestClient, valid_from: object) -> None:
    response = admin_client.post(URL, json=TOKEN_PRICE | {"valid_from": valid_from})

    assert _code(response) == (422, "validation_failed")
    assert [error["field"] for error in response.json()["errors"]] == ["valid_from"]


def test_fiyat_modelin_turune_uymali(admin_client: TestClient) -> None:
    assert _code(admin_client.post(URL, json=IMAGE_PRICE)) == (422, "kind_mismatch")
    assert len(_prices(admin_client)) == 1


def test_litellm_gorsel_modeline_yalnizca_giris_cikis_token_fiyati_girilir(
    admin_client: TestClient,
) -> None:
    created = admin_client.post(MODELS, json=OPENAI_IMAGE)
    assert created.status_code == 201
    url = f"{MODELS}/{created.json()['id']}/prices"
    later = {"valid_from": _in(days=1)}

    assert admin_client.post(url, json=IMAGE_TOKEN_PRICE | later).status_code == 201
    assert _code(admin_client.post(url, json=IMAGE_PRICE | later)) == (422, "kind_mismatch")
    with_cache = IMAGE_TOKEN_PRICE | {"cache_read_per_mtok": 1, "valid_from": _in(days=2)}
    assert _code(admin_client.post(url, json=with_cache)) == (422, "kind_mismatch")


def test_yarim_fiyat_reddedilir(admin_client: TestClient) -> None:
    response = admin_client.post(URL, json=TOKEN_PRICE | {"output_per_mtok": None})

    assert _code(response) == (422, "validation_failed")


def test_uzun_giris_alanlari_gonderilmezse_bos_kalir(admin_client: TestClient) -> None:
    sent = {name: value for name, value in TOKEN_PRICE.items() if not name.startswith("long_")}

    response = admin_client.post(URL, json=sent)

    assert response.status_code == 201
    long = {value for name, value in response.json().items() if name.startswith("long_")}
    assert long == {None}


@pytest.mark.parametrize(
    "changes",
    [
        {"long_above_tokens": None},
        {"long_input_per_mtok": None},
        {"long_output_per_mtok": None},
        # Yalnızca zamlı önbellek fiyatı kalır.
        {"long_above_tokens": None, "long_input_per_mtok": None, "long_output_per_mtok": None},
        {"long_above_tokens": 0},
        # Sütun integer, sınırı bu sayının bir altı.
        {"long_above_tokens": 2**31},
        {"long_input_per_mtok": -1},
    ],
)
def test_yarim_ya_da_gecersiz_uzun_giris_fiyati_reddedilir(
    admin_client: TestClient, changes: dict[str, int | None]
) -> None:
    response = admin_client.post(URL, json=TOKEN_PRICE | changes)

    assert _code(response) == (422, "validation_failed")
    assert len(_prices(admin_client)) == 1


def test_birim_fiyatinda_arama_fiyati_olamaz(admin_client: TestClient) -> None:
    response = admin_client.post(URL, json=IMAGE_PRICE | {"web_search_per_call": 1})

    assert _code(response) == (422, "validation_failed")


def test_arama_yetenegi_acikken_arama_fiyati_bos_birakilamaz(
    admin_client: TestClient, engine: Engine
) -> None:
    with engine.begin() as connection:
        connection.execute(
            update(models)
            .where(models.c.id == FAKE_MODEL_ID)
            .values(provider="openai", capabilities=["web_search"])
        )

    response = admin_client.post(URL, json=TOKEN_PRICE | {"web_search_per_call": None})

    assert _code(response) == (422, "validation_failed")
    assert response.json()["errors"] == [{"field": "web_search_per_call", "code": "invalid"}]
    assert admin_client.post(URL, json=TOKEN_PRICE).status_code == 201


def test_birim_fiyatinda_uzun_giris_olamaz(admin_client: TestClient) -> None:
    long = {name: value for name, value in TOKEN_PRICE.items() if name.startswith("long_")}

    assert _code(admin_client.post(URL, json=IMAGE_PRICE | long)) == (422, "validation_failed")


def test_ayni_anda_baslayan_ikinci_fiyat_eklenemez(admin_client: TestClient) -> None:
    body = TOKEN_PRICE | {"valid_from": _in(days=1)}
    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(lambda _: admin_client.post(URL, json=body), range(2)))

    added, refused = sorted(answers, key=lambda answer: answer.status_code)
    assert added.status_code == 201
    assert _code(refused) == (409, "price_exists")
    assert len(_audit_logs(admin_client)) == 1


def test_ayni_anda_baska_modelin_fiyati_baslayabilir(admin_client: TestClient) -> None:
    body = TOKEN_PRICE | {"valid_from": _in(days=1)}
    ids = [model["id"] for model in admin_client.get(MODELS).json()["items"][:2]]

    answers = [admin_client.post(f"{MODELS}/{id_}/prices", json=body) for id_ in ids]

    assert [answer.status_code for answer in answers] == [201, 201]


def test_ekleme_denetim_kaydina_yazilir(admin_client: TestClient, admin_id: uuid.UUID) -> None:
    sent = TOKEN_PRICE | {"valid_from": "2099-12-31T23:00:00+03:00"}
    price_id = admin_client.post(URL, json=sent).json()["id"]

    (log,) = _audit_logs(admin_client)
    assert (log["action"], log["target_type"]) == ("model.price_created", "model")
    assert (log["target_id"], log["actor_user_id"]) == (str(FAKE_MODEL_ID), str(admin_id))
    assert log["before"] is None
    assert log["after"] == TOKEN_PRICE | {
        "price_id": price_id,
        "valid_from": "2099-12-31T20:00:00+00:00",
    }


def test_denetim_kaydi_yazilamazsa_fiyat_da_eklenmez(
    admin_client: TestClient, empty_database_url: str
) -> None:
    engine = create_engine(empty_database_url)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE tbl_audit_logs"))
    engine.dispose()

    with pytest.raises(ProgrammingError):
        admin_client.post(URL, json=TOKEN_PRICE)

    assert len(_prices(admin_client)) == 1


# Silme


@pytest.fixture
def scheduled(admin_client: TestClient) -> dict[str, Any]:
    """Henüz başlamamış fiyat."""
    sent = TOKEN_PRICE | {"valid_from": "2099-12-31T23:00:00+03:00"}
    price: dict[str, Any] = admin_client.post(URL, json=sent).json()
    return price


def test_baslamamis_fiyat_silinir_ve_kayda_yazilir(
    admin_client: TestClient, admin_id: uuid.UUID, scheduled: dict[str, Any]
) -> None:
    response = admin_client.delete(f"{URL}/{scheduled['id']}")

    assert (response.status_code, response.content) == (204, b"")
    assert [price["id"] for price in _prices(admin_client)] == [str(FAKE_PRICE_ID)]
    log, _ = _audit_logs(admin_client)
    assert (log["action"], log["target_type"]) == ("model.price_deleted", "model")
    assert (log["target_id"], log["actor_user_id"]) == (str(FAKE_MODEL_ID), str(admin_id))
    assert log["before"] == TOKEN_PRICE | {
        "price_id": scheduled["id"],
        "valid_from": "2099-12-31T20:00:00+00:00",
    }
    assert log["after"] is None


def test_baslamis_fiyat_silinemez(admin_client: TestClient) -> None:
    response = admin_client.delete(f"{URL}/{FAKE_PRICE_ID}")

    assert _code(response) == (409, "price_already_effective")
    assert len(_prices(admin_client)) == 1
    assert _audit_logs(admin_client) == []


def test_olmayan_ya_da_baska_modelin_fiyati_404_alir(
    admin_client: TestClient, scheduled: dict[str, Any]
) -> None:
    items = admin_client.get(MODELS).json()["items"]
    other = next(model["id"] for model in items if model["code"] == "fake-slow")

    for path in (
        f"{URL}/{uuid.uuid4()}",
        f"{MODELS}/{uuid.uuid4()}/prices/{scheduled['id']}",
        f"{MODELS}/{other}/prices/{scheduled['id']}",
        # Başlamış olsa da başka modelin fiyatı hakkında bilgi verilmez.
        f"{MODELS}/{other}/prices/{FAKE_PRICE_ID}",
    ):
        assert _code(admin_client.delete(path)) == (404, "not_found")
    assert len(_prices(admin_client)) == 2


def test_iki_silme_isteginden_biri_siler(
    admin_client: TestClient, scheduled: dict[str, Any]
) -> None:
    path = f"{URL}/{scheduled['id']}"
    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(lambda _: admin_client.delete(path), range(2)))

    assert sorted(answer.status_code for answer in answers) == [204, 404]
    assert [log["action"] for log in _audit_logs(admin_client)] == [
        "model.price_deleted",
        "model.price_created",
    ]


def test_denetim_kaydi_yazilamazsa_fiyat_silinmez(
    admin_client: TestClient, empty_database_url: str, scheduled: dict[str, Any]
) -> None:
    engine = create_engine(empty_database_url)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE tbl_audit_logs"))
    engine.dispose()

    with pytest.raises(ProgrammingError):
        admin_client.delete(f"{URL}/{scheduled['id']}")

    assert len(_prices(admin_client)) == 2
