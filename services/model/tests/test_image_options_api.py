"""Görsel modelinin boyut tablosu ve tablosu hazır olmadan açılamaması: gerçek uygulama ve
PostgreSQL ile."""

import uuid
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, func, select, update

from model_service.adapters.tables import model_image_options, models
from model_service.seed import FAKE_IMAGE_MODELS, FAKE_MODEL_ID

pytestmark = pytest.mark.usefixtures("seeded")
URL = "/v1/admin/models"
NO_PRICE: dict[str, Any] = {
    "input_per_mtok": None,
    "output_per_mtok": None,
    "cache_read_per_mtok": None,
    "cache_write_per_mtok": None,
    "unit": None,
    "unit_price": None,
}
TOKEN_PRICED: dict[str, Any] = {
    "code": "gpt-image",
    "display_name": "GPT Image",
    "provider": "openai",
    "gateway": "litellm",
    "gateway_model_name": "openai/gpt-image-2.6-flare",
    "kind": "image",
    "capabilities": [],
    "context_window": None,
    "max_output_tokens": None,
    "price": NO_PRICE | {"input_per_mtok": 500_000_000, "output_per_mtok": 3_000_000_000},
}
UNIT_PRICED: dict[str, Any] = TOKEN_PRICED | {
    "code": "flux",
    "provider": "fal",
    "gateway": "fal",
    "gateway_model_name": "fal-ai/flux",
    "price": NO_PRICE | {"unit": "image", "unit_price": 1},
}
SIZES = {"square": (1024, 1024), "landscape": (1536, 1024), "portrait": (1024, 1536)}
OPTIONAL_SIZES = {"wide": (1536, 512), "tall": (512, 1536)}
TOKENS = {"low": 272, "medium": 1056}
ALL = [(aspect, quality) for aspect in SIZES for quality in TOKENS]


def _row(aspect: str, quality: str, *, measured: bool = True, **changes: Any) -> dict[str, Any]:
    width, height = (SIZES | OPTIONAL_SIZES)[aspect]
    # Yatay ve dikey görsel karenin bir buçuk katı token tutar (#350).
    tokens = TOKENS[quality] if aspect == "square" else TOKENS[quality] * 3 // 2
    row = {
        "aspect": aspect,
        "quality": quality,
        "width": width,
        "height": height,
        "expected_output_tokens": tokens,
        "measured": measured,
    }
    return row | changes


def _table(*, measured: bool = True) -> list[dict[str, Any]]:
    return [_row(aspect, quality, measured=measured) for aspect, quality in ALL]


def _unit_table() -> list[dict[str, Any]]:
    return [_row(a, q, measured=False, expected_output_tokens=None) for a, q in ALL]


def _keys(rows: list[tuple[str, str]]) -> list[dict[str, str]]:
    return [{"aspect": aspect, "quality": quality} for aspect, quality in rows]


def _create(client: TestClient, body: dict[str, Any]) -> str:
    response = client.post(URL, json=body)
    assert response.status_code == 201, response.text
    return f"{URL}/{response.json()['id']}"


@pytest.fixture
def token_priced(admin_client: TestClient) -> str:
    """LiteLLM'deki, henüz açılmamış görsel modelinin adresi."""
    return _create(admin_client, TOKEN_PRICED)


def _put(client: TestClient, url: str, rows: list[dict[str, Any]]) -> httpx2.Response:
    return client.put(f"{url}/image-options", json={"image_options": rows})


def _problem(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def _audit_logs(client: TestClient) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = client.get("/v1/admin/model/audit-logs").json()["items"]
    return items


# Tabloyu yazma


def test_tablo_bastan_yazilir_sirali_doner_ve_denetim_kaydina_yazilir(
    admin_client: TestClient, token_priced: str, engine: Engine, admin_id: uuid.UUID
) -> None:
    first = _put(admin_client, token_priced, list(reversed(_table(measured=False))))
    assert first.status_code == 200, first.text
    assert first.json()["image_options"] == _table(measured=False)
    assert admin_client.get(token_priced).json()["image_options"] == _table(measured=False)

    second = _put(admin_client, token_priced, _table())
    assert second.json()["image_options"] == _table()

    log = _audit_logs(admin_client)[0]
    assert (log["action"], log["target_id"]) == (
        "model.image_options_changed",
        token_priced.rsplit("/", 1)[1],
    )
    assert log["before"] == {"image_options": _table(measured=False)}
    assert log["after"] == {"image_options": _table()}
    with engine.connect() as connection:
        written = model_image_options.c.model_id == uuid.UUID(token_priced.rsplit("/", 1)[1])
        query = select(model_image_options.c.updated_by).where(written)
        writers = connection.execute(query).scalars().all()
    assert set(writers) == {admin_id}


def test_ayni_tablo_yeniden_yazilirsa_hicbir_sey_yazilmaz(
    admin_client: TestClient, token_priced: str
) -> None:
    _put(admin_client, token_priced, _table())
    logs = len(_audit_logs(admin_client))

    assert _put(admin_client, token_priced, _table()).status_code == 200

    assert len(_audit_logs(admin_client)) == logs


@pytest.mark.parametrize("missing", [[0], [5], [0, 1, 2, 3, 4, 5]])
def test_eksik_tablo_eksik_satirlariyla_reddedilir(
    admin_client: TestClient, token_priced: str, missing: list[int]
) -> None:
    rows = [row for index, row in enumerate(_table()) if index not in missing]

    response = _put(admin_client, token_priced, rows)

    assert _problem(response) == (422, "image_options_incomplete")
    assert response.json()["rows"] == _keys([ALL[index] for index in missing])


def test_genis_ve_uzun_satir_istege_baglidir(admin_client: TestClient, token_priced: str) -> None:
    rows = [*_table(), _row("wide", "medium"), _row("tall", "low")]

    response = _put(admin_client, token_priced, rows)

    assert response.status_code == 200
    assert response.json()["image_options"] == rows


def test_ayni_oran_ve_kalite_iki_kez_gonderilemez(
    admin_client: TestClient, token_priced: str
) -> None:
    rows = [*_table()[:5], _row("square", "low")]

    response = _put(admin_client, token_priced, rows)

    assert _problem(response) == (422, "validation_failed")
    assert response.json()["errors"] == [{"field": "image_options", "code": "invalid"}]


@pytest.mark.parametrize(
    "row",
    [
        _row("square", "low", width=1536),
        _row("landscape", "low", width=1024, height=1536),
        _row("portrait", "low", width=1024, height=1024),
        _row("square", "low", width=0, height=0),
        _row("square", "low", width=9000, height=9000),
        _row("square", "low", expected_output_tokens=0),
        _row("square", "low") | {"aspect": "panorama"},
        _row("wide", "low", height=769),
        _row("tall", "low", width=769),
        _row("square", "low") | {"quality": "high"},
    ],
)
def test_gecersiz_satir_reddedilir(
    admin_client: TestClient, token_priced: str, row: dict[str, Any]
) -> None:
    response = _put(admin_client, token_priced, [row, *_table()[1:]])

    assert _problem(response) == (422, "validation_failed")


def test_altidan_fazla_satir_gonderilemez(admin_client: TestClient, token_priced: str) -> None:
    response = _put(admin_client, token_priced, [*_table(), _row("square", "low")])

    assert _problem(response) == (422, "validation_failed")


def test_token_fiyatli_modelde_her_satirin_token_sayisi_olmali(
    admin_client: TestClient, token_priced: str
) -> None:
    rows = [_row("square", "low", measured=False, expected_output_tokens=None), *_table()[1:]]

    response = _put(admin_client, token_priced, rows)

    assert _problem(response) == (422, "image_options_incomplete")
    assert response.json()["rows"] == _keys([("square", "low")])


def test_acik_modele_olculmemis_satir_yazilamaz_test_modeline_yazilir(
    admin_client: TestClient, token_priced: str
) -> None:
    _put(admin_client, token_priced, _table())
    admin_client.post(f"{token_priced}/activate")
    rows = [*_table()[:4], *_table(measured=False)[4:]]

    response = _put(admin_client, token_priced, rows)

    assert _problem(response) == (422, "image_options_incomplete")
    assert response.json()["rows"] == _keys(ALL[4:])
    assert admin_client.get(token_priced).json()["image_options"] == _table()

    admin_client.post(f"{token_priced}/deactivate")
    assert _put(admin_client, token_priced, rows).status_code == 200


def test_gorsel_basina_fiyatli_modelde_token_sayisi_olmaz(admin_client: TestClient) -> None:
    url = _create(admin_client, UNIT_PRICED)

    assert _put(admin_client, url, _unit_table()).status_code == 200
    assert _problem(_put(admin_client, url, _table(measured=False))) == (422, "kind_mismatch")
    measured = [_row("square", "low", expected_output_tokens=None), *_unit_table()[1:]]
    assert _problem(_put(admin_client, url, measured)) == (422, "kind_mismatch")


def test_metin_modeline_tablo_yazilamaz(admin_client: TestClient) -> None:
    response = _put(admin_client, f"{URL}/{FAKE_MODEL_ID}", _table())

    assert _problem(response) == (422, "kind_mismatch")


def test_olmayan_model_404_alir(admin_client: TestClient) -> None:
    response = _put(admin_client, f"{URL}/{uuid.uuid4()}", _table())

    assert _problem(response) == (404, "not_found")


# Açma


def test_tablo_tam_ve_olculmus_olmadan_model_acilamaz(
    admin_client: TestClient, token_priced: str
) -> None:
    empty = admin_client.post(f"{token_priced}/activate")
    assert _problem(empty) == (422, "image_options_incomplete")
    assert empty.json()["rows"] == _keys(ALL)

    _put(admin_client, token_priced, [*_table()[:2], *_table(measured=False)[2:]])
    estimated = admin_client.post(f"{token_priced}/activate")
    assert _problem(estimated) == (422, "image_options_incomplete")
    assert estimated.json()["rows"] == _keys(ALL[2:])
    assert admin_client.get(token_priced).json()["status"] == "test"

    _put(admin_client, token_priced, _table())
    opened = admin_client.post(f"{token_priced}/activate")
    assert (opened.status_code, opened.json()["status"]) == (200, "active")
    assert admin_client.post(f"{token_priced}/activate").status_code == 200


def test_kapali_sahte_gorsel_modeli_acilip_gorsel_kuralina_secilir(
    admin_client: TestClient, engine: Engine
) -> None:
    # Görsel hatalarını yerelde denemenin yolu (model README): seed sahte hata modelini kapalı ve
    # ölçülmüş tablosuyla getirir (test_seed.py), panelden açılır, sonra görsel kuralına seçilir.
    [model] = [model for model in FAKE_IMAGE_MODELS if model.name == "fake-image-error"]
    with engine.begin() as connection:
        connection.execute(
            update(models)
            .where(models.c.id == model.id)
            .values(status="inactive", deactivated_at=func.now())
        )
    rule = {"primary_model_id": str(model.id), "fallback_model_id": None}

    closed = admin_client.put("/v1/admin/routing-rules/image", json=rule)
    opened = admin_client.post(f"{URL}/{model.id}/activate")
    chosen = admin_client.put("/v1/admin/routing-rules/image", json=rule)

    assert _problem(closed) == (422, "model_not_active")
    assert (opened.status_code, opened.json()["status"]) == (200, "active")
    assert chosen.json()["primary_model_id"] == str(model.id)


def test_gorsel_basina_fiyatli_model_tablosuyla_acilir(admin_client: TestClient) -> None:
    url = _create(admin_client, UNIT_PRICED)
    assert _problem(admin_client.post(f"{url}/activate")) == (422, "image_options_incomplete")

    _put(admin_client, url, _unit_table())

    assert admin_client.post(f"{url}/activate").json()["status"] == "active"


def test_metin_modeli_tablosuz_acilir(admin_client: TestClient, engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(update(models).where(models.c.id == FAKE_MODEL_ID).values(status="test"))

    assert admin_client.post(f"{URL}/{FAKE_MODEL_ID}/activate").json()["status"] == "active"


# Aynı anda gelen işlemler


def test_acilirken_olculmemis_tablo_yazilamaz(
    admin_client: TestClient, token_priced: str, blocked: Callable[..., Any]
) -> None:
    _put(admin_client, token_priced, _table())
    model_id = uuid.UUID(token_priced.rsplit("/", 1)[1])

    def activate(connection: Connection) -> None:
        connection.execute(update(models).where(models.c.id == model_id).values(status="active"))

    estimated = _table(measured=False)
    with blocked(activate, lambda: _put(admin_client, token_priced, estimated)) as answers:
        pass

    assert _problem(answers[0].result()) == (422, "image_options_incomplete")
