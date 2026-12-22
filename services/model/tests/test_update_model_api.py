"""Modeli değiştirme, aktif ve pasif yapma uçları: gerçek uygulama ve PostgreSQL ile."""

import uuid
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, update

from model_service.adapters.tables import model_prices, models
from model_service.seed import FAKE_MODEL_ID

pytestmark = pytest.mark.usefixtures("seeded")
URL = "/v1/admin/models"
IN_RULES = f"{URL}/{FAKE_MODEL_ID}"
IMAGE: dict[str, Any] = {
    "code": "flux",
    "display_name": "Flux",
    "provider": "fal",
    "gateway": "fal",
    "gateway_model_name": "fal-ai/flux",
    "kind": "image",
    "capabilities": [],
    "context_window": None,
    "max_output_tokens": None,
    "price": {
        "input_per_mtok": None,
        "output_per_mtok": None,
        "cache_read_per_mtok": None,
        "cache_write_per_mtok": None,
        "unit": "image",
        "unit_price": 1,
    },
}


@pytest.fixture
def active(admin_client: TestClient) -> str:
    """Hiçbir kuralda kullanılmayan aktif modelin adresi."""
    items = admin_client.get(URL).json()["items"]
    return next(f"{URL}/{item['id']}" for item in items if item["code"] == "fake-slow")


@pytest.fixture
def in_test(active: str, engine: Engine) -> str:
    """Aynı model, henüz hiç açılmamış hali."""
    with engine.begin() as connection:
        connection.execute(
            update(models)
            .where(models.c.code == "fake-slow")
            .values(status="test", activated_at=None)
        )
    return active


def _audit_logs(client: TestClient) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = client.get("/v1/admin/model/audit-logs").json()["items"]
    return items


def _changes(client: TestClient) -> list[tuple[str, Any, Any]]:
    """Denetim kayıtları, en yeniden eskiye."""
    return [(log["action"], log["before"], log["after"]) for log in _audit_logs(client)]


def _code(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


# Değiştirme


def test_yalnizca_gonderilen_alanlar_degisir(
    admin_client: TestClient, admin_id: uuid.UUID, active: str
) -> None:
    before = admin_client.get(active).json()

    response = admin_client.patch(active, json={"display_name": "Yeni ad", "capabilities": ["x"]})

    assert response.status_code == 200
    after = response.json()
    assert after.pop("updated_at") > before.pop("updated_at")
    assert after == before | {"display_name": "Yeni ad", "capabilities": ["x"]}
    (log,) = _audit_logs(admin_client)
    assert (log["actor_user_id"], log["target_type"]) == (str(admin_id), "model")
    assert log["target_id"] == before["id"]
    assert _changes(admin_client) == [
        (
            "model.updated",
            {"display_name": "Yavaş sahte model", "capabilities": []},
            {"display_name": "Yeni ad", "capabilities": ["x"]},
        )
    ]


def test_arama_yetenegi_yalnizca_arama_fiyati_varken_acilir(
    admin_client: TestClient, active: str, engine: Engine
) -> None:
    change = {"capabilities": ["web_search"]}
    with engine.begin() as connection:
        connection.execute(update(models).values(provider="openai"))
    refused = admin_client.patch(active, json=change)
    assert _code(refused) == (422, "validation_failed")
    assert refused.json()["errors"] == [{"field": "capabilities", "code": "invalid"}]

    with engine.begin() as connection:
        connection.execute(update(model_prices).values(web_search_per_call=1_000_000))

    assert admin_client.patch(active, json=change).json()["capabilities"] == ["web_search"]


def test_openai_disindaki_modelde_arama_acilamaz(
    admin_client: TestClient, active: str, engine: Engine
) -> None:
    with engine.begin() as connection:
        connection.execute(update(model_prices).values(web_search_per_call=1_000_000))
        connection.execute(update(models).values(provider="deepseek"))

    refused = admin_client.patch(active, json={"capabilities": ["web_search"]})

    assert _code(refused) == (422, "validation_failed")


def test_ayni_deger_gonderilirse_hicbir_sey_yazilmaz(admin_client: TestClient, active: str) -> None:
    before = admin_client.get(active).json()

    # Aktif modelin geçit adı kilitli, ama aynı ad bir değişiklik değildir.
    same = {name: before[name] for name in ("display_name", "gateway_model_name", "capabilities")}
    response = admin_client.patch(active, json=same)

    assert (response.status_code, response.json()) == (200, before)
    assert _changes(admin_client) == []


def test_gecit_adi_yalnizca_test_durumunda_degisir(admin_client: TestClient, in_test: str) -> None:
    change = {"gateway_model_name": "yeni-ad"}
    assert admin_client.patch(in_test, json=change).json()["gateway_model_name"] == "yeni-ad"
    change = {"gateway_model_name": "baska-ad"}

    admin_client.post(f"{in_test}/activate")
    assert _code(admin_client.patch(in_test, json=change)) == (422, "field_locked")
    admin_client.post(f"{in_test}/deactivate")
    assert _code(admin_client.patch(in_test, json=change)) == (422, "field_locked")


def test_baska_modelin_gecit_adi_alinamaz(admin_client: TestClient, in_test: str) -> None:
    response = admin_client.patch(in_test, json={"gateway_model_name": "fake-chat"})

    assert _code(response) == (409, "gateway_model_taken")
    assert _changes(admin_client) == []


@pytest.mark.parametrize("field", ["code", "provider", "gateway", "kind"])
def test_hic_degismeyen_alan_gonderilirse_istek_reddedilir(
    admin_client: TestClient, in_test: str, field: str
) -> None:
    assert _code(admin_client.patch(in_test, json={field: "x"})) == (422, "field_locked")
    response = admin_client.patch(in_test, json={field: "x", "display_name": "Yeni"})
    assert _code(response) == (422, "field_locked")
    assert _changes(admin_client) == []


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({}, "body"),
        # Durum bu uçtan değişmez. Sessizce yok sayılırsa admin değiştirdiğini sanırdı.
        ({"status": "inactive"}, "body"),
        ({"display_name": None}, "display_name"),
        ({"display_name": ""}, "display_name"),
        ({"capabilities": ["a", "a"]}, "capabilities"),
        ({"context_window": None}, "context_window"),
        ({"max_output_tokens": None}, "max_output_tokens"),
        ({"reasoning_effort": "high"}, "reasoning_effort"),
        ({"reasoning_effort": ""}, "reasoning_effort"),
        # Modelin penceresi 128000, cevap sınırı 4096.
        ({"context_window": 4096}, "context_window"),
        ({"max_output_tokens": 128_000}, "max_output_tokens"),
        ({"context_window": 10, "max_output_tokens": 10}, "max_output_tokens"),
    ],
)
def test_gecersiz_degisiklik_alaniyla_bildirilir(
    admin_client: TestClient, active: str, change: dict[str, Any], field: str
) -> None:
    response = admin_client.patch(active, json=change)

    assert _code(response) == (422, "validation_failed")
    assert [error["field"] for error in response.json()["errors"]] == [field]


def test_iki_sinir_birlikte_degisebilir(admin_client: TestClient, active: str) -> None:
    body = admin_client.patch(active, json={"context_window": 100, "max_output_tokens": 50}).json()

    assert (body["context_window"], body["max_output_tokens"]) == (100, 50)


@pytest.mark.parametrize("effort", ["none", "low", "medium"])
def test_dusunme_ayari_kaydedilir_ve_denetim_kaydina_yazilir(
    admin_client: TestClient, active: str, effort: str
) -> None:
    response = admin_client.patch(active, json={"reasoning_effort": effort})

    assert response.status_code == 200
    # Uç hata vermeden eski değeri saklayabilirdi, bu yüzden model yeniden okunur.
    assert admin_client.get(active).json()["reasoning_effort"] == effort
    assert _changes(admin_client) == [
        ("model.updated", {"reasoning_effort": None}, {"reasoning_effort": effort})
    ]


def test_null_dusunme_ayarini_bosaltir_gonderilmeyen_alan_ayni_kalir(
    admin_client: TestClient, active: str
) -> None:
    admin_client.patch(active, json={"reasoning_effort": "low"})

    admin_client.patch(active, json={"display_name": "Yeni ad"})
    assert admin_client.get(active).json()["reasoning_effort"] == "low"

    admin_client.patch(active, json={"reasoning_effort": None})
    assert admin_client.get(active).json()["reasoning_effort"] is None
    # En yeni kayıt üstte: ayarın boşaltılması da geçmişe yazılır.
    assert _changes(admin_client)[0] == (
        "model.updated",
        {"reasoning_effort": "low"},
        {"reasoning_effort": None},
    )


def test_gorsel_modeline_dusunme_ayari_verilemez(admin_client: TestClient) -> None:
    image = f"{URL}/{admin_client.post(URL, json=IMAGE).json()['id']}"

    assert admin_client.patch(image, json={"reasoning_effort": None}).status_code == 200
    response = admin_client.patch(image, json={"reasoning_effort": "low"})
    assert _code(response) == (422, "validation_failed")
    assert response.json()["errors"] == [{"field": "reasoning_effort", "code": "invalid"}]


def test_gorsel_modeline_token_siniri_verilemez(admin_client: TestClient) -> None:
    image = f"{URL}/{admin_client.post(URL, json=IMAGE).json()['id']}"

    assert admin_client.patch(image, json={"context_window": None}).status_code == 200
    response = admin_client.patch(image, json={"context_window": 10})
    assert response.json()["errors"] == [{"field": "context_window", "code": "invalid"}]


# Açma ve kapama


def test_model_acilir_kapanir_ve_yeniden_acilir(admin_client: TestClient, in_test: str) -> None:
    opened = admin_client.post(f"{in_test}/activate").json()
    assert (opened["status"], opened["deactivated_at"]) == ("active", None)
    assert opened["activated_at"] is not None

    closed = admin_client.post(f"{in_test}/deactivate").json()
    assert closed["status"] == "inactive"
    assert closed["deactivated_at"] >= closed["activated_at"] == opened["activated_at"]

    reopened = admin_client.post(f"{in_test}/activate").json()
    # activated_at ilk açılışın zamanıdır.
    assert reopened["activated_at"] == opened["activated_at"]
    assert (reopened["status"], reopened["deactivated_at"]) == ("active", None)
    assert _changes(admin_client) == [
        ("model.activated", {"status": "inactive"}, {"status": "active"}),
        ("model.deactivated", {"status": "active"}, {"status": "inactive"}),
        ("model.activated", {"status": "test"}, {"status": "active"}),
    ]


@pytest.mark.parametrize("action", ["activate", "deactivate"])
def test_ikinci_istek_hicbir_seyi_degistirmez(
    admin_client: TestClient, in_test: str, action: str
) -> None:
    first = admin_client.post(f"{in_test}/{action}").json()
    second = admin_client.post(f"{in_test}/{action}")

    assert (second.status_code, second.json()) == (200, first)
    assert len(_changes(admin_client)) == 1


def test_kuralda_kullanilan_model_kapatilamaz(admin_client: TestClient) -> None:
    response = admin_client.post(f"{IN_RULES}/deactivate")

    assert _code(response) == (409, "model_in_use")
    assert response.json()["used_in_rules"] == ["default", "trial"]
    assert admin_client.get(IN_RULES).json()["status"] == "active"
    assert _changes(admin_client) == []


def test_olmayan_model_404_alir(admin_client: TestClient) -> None:
    missing = f"{URL}/{uuid.uuid4()}"

    assert _code(admin_client.patch(missing, json={"display_name": "Ad"})) == (404, "not_found")
    assert _code(admin_client.post(f"{missing}/activate")) == (404, "not_found")
    assert _code(admin_client.post(f"{missing}/deactivate")) == (404, "not_found")


# Aynı anda gelen işlemler. Kapatma ile kural yazmanın yarışı test_put_rule_api.py'de.


def test_acilirken_gecit_adi_degistirilemez(
    admin_client: TestClient, in_test: str, blocked: Callable[..., Any]
) -> None:
    def activate(connection: Connection) -> None:
        connection.execute(
            update(models).where(models.c.code == "fake-slow").values(status="active")
        )

    change = {"gateway_model_name": "baska-ad"}
    with blocked(activate, lambda: admin_client.patch(in_test, json=change)) as answers:
        pass

    assert _code(answers[0].result()) == (422, "field_locked")
