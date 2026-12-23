"""Kural yazma ucu: gerçek uygulama ve PostgreSQL ile."""

import uuid
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, insert, select, text, update
from sqlalchemy.exc import ProgrammingError

from model_service.adapters.tables import models, routing_rules
from model_service.seed import FAKE_MODEL_ID, SYSTEM_USER_ID

pytestmark = pytest.mark.usefixtures("seeded")
MODELS = "/v1/admin/models"
URL = "/v1/admin/routing-rules"
CHAT = str(FAKE_MODEL_ID)


def _body(primary: str, fallback: str | None = None) -> dict[str, str | None]:
    return {"primary_model_id": primary, "fallback_model_id": fallback}


def _code(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def _rules(client: TestClient) -> dict[str, dict[str, Any]]:
    return {rule["task_type"]: rule for rule in client.get(URL).json()["items"]}


def _changes(client: TestClient) -> list[tuple[str, str, Any, Any]]:
    """Denetim kayıtları, en yeniden eskiye."""
    logs = client.get("/v1/admin/model/audit-logs").json()["items"]
    return [(log["action"], log["target_id"], log["before"], log["after"]) for log in logs]


@pytest.fixture
def slow(seeded: None, admin_client: TestClient) -> str:
    """Hiçbir kuralda kullanılmayan aktif model."""
    items = admin_client.get(MODELS).json()["items"]
    return next(str(model["id"]) for model in items if model["code"] == "fake-slow")


@pytest.fixture
def image(engine: Engine) -> str:
    """Aktif görsel modeli."""
    model_id = uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            insert(models).values(
                id=model_id,
                code="flux",
                display_name="Flux",
                provider="fal",
                gateway="fal",
                gateway_model_name="fal-ai/flux",
                kind="image",
                capabilities=[],
                status="active",
            )
        )
    return str(model_id)


def test_yeni_kural_acilir(admin_client: TestClient, admin_id: uuid.UUID, slow: str) -> None:
    response = admin_client.put(f"{URL}/coding", json=_body(slow, CHAT))

    assert response.status_code == 201
    body = response.json()
    assert (body["task_type"], body["updated_by"]) == ("coding", str(admin_id))
    assert (body["primary_model_id"], body["fallback_model_id"]) == (slow, CHAT)
    assert _rules(admin_client)["coding"] == body
    assert _changes(admin_client) == [("routing_rule.created", "coding", None, _body(slow, CHAT))]


def test_var_olan_kural_degisir(admin_client: TestClient, admin_id: uuid.UUID, slow: str) -> None:
    before = _rules(admin_client)

    response = admin_client.put(f"{URL}/default", json=_body(slow, CHAT))

    assert response.status_code == 200
    body = response.json()
    assert body["updated_by"] == str(admin_id)
    assert body["updated_at"] > before["default"]["updated_at"]
    assert _rules(admin_client) == before | {"default": body}
    assert _changes(admin_client) == [
        ("routing_rule.updated", "default", _body(CHAT), _body(slow, CHAT))
    ]


def test_yalnizca_yedek_eklenip_cikarilabilir(admin_client: TestClient, slow: str) -> None:
    """Yedek boşken karşılaştırma NULL verir, değişiklik sessizce atlanmamalı."""
    for fallback in (slow, None):
        body = admin_client.put(f"{URL}/default", json=_body(CHAT, fallback)).json()
        assert body["fallback_model_id"] == fallback

    assert _changes(admin_client) == [
        (
            "routing_rule.updated",
            "default",
            {"fallback_model_id": slow},
            {"fallback_model_id": None},
        ),
        (
            "routing_rule.updated",
            "default",
            {"fallback_model_id": None},
            {"fallback_model_id": slow},
        ),
    ]


def test_ayni_istek_tekrar_gelirse_hicbir_sey_yazilmaz(admin_client: TestClient) -> None:
    before = _rules(admin_client)["default"]

    response = admin_client.put(f"{URL}/default", json=_body(CHAT))

    # Kuralı başlangıç verisi yazmıştı, updated_by da değişmez.
    assert (response.status_code, response.json()) == (200, before)
    assert _changes(admin_client) == []


# Reddedilen istekler


@pytest.mark.parametrize("status", ["test", "inactive"])
@pytest.mark.parametrize("as_fallback", [False, True])
def test_aktif_olmayan_model_yazilamaz(
    admin_client: TestClient, engine: Engine, slow: str, status: str, as_fallback: bool
) -> None:
    with engine.begin() as connection:
        values = {"status": status, "deactivated_at": text("now()")}
        connection.execute(update(models).where(models.c.code == "fake-slow").values(values))

    body = _body(CHAT, slow) if as_fallback else _body(slow)
    assert _code(admin_client.put(f"{URL}/coding", json=body)) == (422, "model_not_active")
    assert "coding" not in _rules(admin_client)
    assert _changes(admin_client) == []


def test_olmayan_model_yazilamaz(admin_client: TestClient) -> None:
    missing = str(uuid.uuid4())

    for body in (_body(missing), _body(CHAT, missing)):
        assert _code(admin_client.put(f"{URL}/coding", json=body)) == (422, "model_not_active")


def test_gorsel_disindaki_kurallar_yalnizca_metin_modeli_alir(
    admin_client: TestClient, image: str
) -> None:
    for body in (_body(CHAT, image), _body(image, CHAT), _body(image)):
        assert _code(admin_client.put(f"{URL}/coding", json=body)) == (422, "kind_mismatch")


def test_gorsel_kurali_yalnizca_yedeksiz_gorsel_modeli_alir(
    admin_client: TestClient, image: str
) -> None:
    assert _code(admin_client.put(f"{URL}/image", json=_body(CHAT))) == (422, "kind_mismatch")
    with_fallback = admin_client.put(f"{URL}/image", json=_body(image, CHAT))
    assert _code(with_fallback) == (422, "validation_failed")
    assert with_fallback.json()["errors"] == [{"field": "fallback_model_id", "code": "invalid"}]

    assert admin_client.put(f"{URL}/image", json=_body(image)).is_success


@pytest.mark.parametrize("task_type", ["router", "conversation_summary"])
def test_yardimci_kurallar_yalnizca_yedeksiz_metin_modeli_alir(
    admin_client: TestClient, slow: str, image: str, task_type: str
) -> None:
    url = f"{URL}/{task_type}"
    assert _code(admin_client.put(url, json=_body(image))) == (422, "kind_mismatch")
    with_fallback = admin_client.put(url, json=_body(CHAT, slow))
    assert with_fallback.json()["errors"] == [{"field": "fallback_model_id", "code": "invalid"}]

    assert admin_client.put(url, json=_body(CHAT)).is_success


@pytest.mark.parametrize("task_type", ["default", "trial"])
def test_default_ve_trial_yalnizca_metin_modeli_alir(
    admin_client: TestClient, image: str, task_type: str
) -> None:
    response = admin_client.put(f"{URL}/{task_type}", json=_body(image))

    assert _code(response) == (422, "kind_mismatch")


@pytest.mark.parametrize(
    ("task_type", "body", "field"),
    [
        ("coding", _body(CHAT, CHAT), "fallback_model_id"),
        # Yedek yoksa null yazılır. Alan unutulduysa admin yedeği sildiğini fark etmezdi.
        ("coding", {"primary_model_id": CHAT}, "fallback_model_id"),
        ("coding", {"primary_model_id": None, "fallback_model_id": None}, "primary_model_id"),
        ("Coding", _body(CHAT), "task_type"),
    ],
)
def test_gecersiz_alan_adiyla_bildirilir(
    admin_client: TestClient, task_type: str, body: dict[str, Any], field: str
) -> None:
    response = admin_client.put(f"{URL}/{task_type}", json=body)

    assert _code(response) == (422, "validation_failed")
    assert [error["field"] for error in response.json()["errors"]] == [field]


def test_denetim_kaydi_yazilamazsa_kural_degismez(
    admin_client: TestClient, engine: Engine, slow: str
) -> None:
    before = _rules(admin_client)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE tbl_audit_logs"))

    with pytest.raises(ProgrammingError):
        admin_client.put(f"{URL}/default", json=_body(slow))

    assert _rules(admin_client) == before


# Aynı anda gelen işlemler


def test_kural_yazilirken_model_kapatilamaz(
    admin_client: TestClient, slow: str, blocked: Callable[..., Any]
) -> None:
    """PUT modeli kilitler ve kural satırında bekler. Kapatma isteği de PUT'u bekler."""

    def hold_rule(connection: Connection) -> None:
        rule = select(routing_rules).where(routing_rules.c.task_type == "default")
        connection.execute(rule.with_for_update())

    with blocked(
        hold_rule,
        lambda: admin_client.put(f"{URL}/default", json=_body(slow)),
        lambda: admin_client.post(f"{MODELS}/{slow}/deactivate"),
    ) as (written, closed):
        pass

    assert written.result().status_code == 200
    assert _code(closed.result()) == (409, "model_in_use")
    assert closed.result().json()["used_in_rules"] == ["default"]


def test_kapatilan_model_kurala_yazilamaz(
    admin_client: TestClient, slow: str, blocked: Callable[..., Any]
) -> None:
    def deactivate(connection: Connection) -> None:
        model = models.c.code == "fake-slow"
        connection.execute(select(models.c.id).where(model).with_for_update())
        values = {"status": "inactive", "deactivated_at": text("now()")}
        connection.execute(update(models).where(model).values(values))

    request = lambda: admin_client.put(f"{URL}/coding", json=_body(slow))  # noqa: E731
    with blocked(deactivate, request) as (answer,):
        pass

    assert _code(answer.result()) == (422, "model_not_active")


def test_ayni_kurali_acan_iki_istekten_ikincisi_degistirir(
    admin_client: TestClient, slow: str, blocked: Callable[..., Any]
) -> None:
    """Eski değer, beklerken yazılan değerdir. Yoksa denetim kaydı yanlış olurdu."""

    def create_rule(connection: Connection) -> None:
        connection.execute(
            insert(routing_rules).values(
                id=uuid.uuid4(),
                task_type="coding",
                primary_model_id=FAKE_MODEL_ID,
                updated_by=SYSTEM_USER_ID,
            )
        )

    request = lambda: admin_client.put(f"{URL}/coding", json=_body(slow))  # noqa: E731
    with blocked(create_rule, request) as (answer,):
        pass

    assert answer.result().status_code == 200
    assert _changes(admin_client) == [
        ("routing_rule.updated", "coding", {"primary_model_id": CHAT}, {"primary_model_id": slow})
    ]


def test_modeller_kimlik_sirasiyla_kilitlenir(
    admin_client: TestClient, engine: Engine, slow: str, blocked: Callable[..., Any]
) -> None:
    """Küçük kimlikli modeli beklerken ötekini kilitlemez. Sıra, sözleşmenin kuralıdır."""
    first = uuid.UUID(int=1)
    with engine.begin() as connection:
        # Sonradan eklenir. Sıralama unutulsaydı veritabanı önce eski satırı kilitlerdi.
        row = connection.execute(select(models).where(models.c.code == "fake-slow")).one()
        copy = row._asdict() | {"id": first, "code": "first", "gateway_model_name": "first"}
        connection.execute(insert(models).values(copy))

    def hold_first(connection: Connection) -> None:
        connection.execute(select(models.c.id).where(models.c.id == first).with_for_update())

    request = lambda: admin_client.put(f"{URL}/coding", json=_body(slow, str(first)))  # noqa: E731
    with blocked(hold_first, request) as (answer,), engine.connect() as observer:
        other = select(models.c.id).where(models.c.code == "fake-slow")
        # Satır kilitliyse NOWAIT beklemez, hata verir.
        assert observer.scalar(other.with_for_update(nowait=True)) == uuid.UUID(slow)

    assert answer.result().status_code == 201
