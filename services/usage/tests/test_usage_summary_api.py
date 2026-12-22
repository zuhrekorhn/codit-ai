"""GET /v1/admin/usage/summary: gerçek uygulama ve PostgreSQL ile.

Kayıtlar olaylarla yazılır, yani canlıda izledikleri yoldan gelirler.
"""

import uuid
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.tables import usage_records

pytestmark = pytest.mark.anyio

URL = "/v1/admin/usage/summary"
MEMBER = "message.completed.v1/valid-member-auto"
TRIAL = "message.completed.v1/valid-trial"
FAILED = "message.failed.v1/valid-member-after-fallback"
TRIED = "model.tried.v1/valid-answered"
TRY_TIMEOUT = "model.tried.v1/valid-timeout"
LUNA, TERRA = str(uuid.UUID(int=1)), str(uuid.UUID(int=2))

type Send = Callable[..., Any]


async def _summary(client: AsyncClient, first: str, last: str) -> dict[str, Any]:
    response = await client.get(URL, params={"from": first, "to": last})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_denemeler_harcamaya_girer_istek_sayisina_girmez(
    admin_client: AsyncClient, send: Send
) -> None:
    await send(MEMBER, model_id=LUNA, cost=1_000, platform_cost=0, cost_notes=[])
    await send(FAILED, model_id=LUNA, cost=200, platform_cost=0, cost_notes=["cost_unknown"])
    await send(TRIED, model_id=LUNA, cost=50_000)
    await send(TRY_TIMEOUT, model_id=LUNA)

    totals = (await _summary(admin_client, "2026-12-10", "2026-12-10"))["totals"]

    assert (totals["request_count"], totals["failed_count"], totals["admin_count"]) == (2, 1, 2)
    assert (totals["total_cost"], totals["admin_cost"]) == (51_200, 50_000)
    # Hatanın ve denemenin tamamını platform öder.
    assert totals["platform_cost"] == 50_200
    # Tutarı bilinmeyen hata ve zaman aşımına uğrayan deneme.
    assert totals["unknown_cost_count"] == 2


async def test_bos_gunler_sifirla_doner_ve_gunler_eskiden_yeniye_siralanir(
    admin_client: AsyncClient, send: Send
) -> None:
    await send(MEMBER)

    body = await _summary(admin_client, "2026-12-09", "2026-12-11")

    assert [(day["date"], day["request_count"]) for day in body["days"]] == [
        ("2026-12-09", 0),
        ("2026-12-10", 1),
        ("2026-12-11", 0),
    ]


async def test_gun_istanbulda_gece_yarisi_degisir(admin_client: AsyncClient, send: Send) -> None:
    # İstanbul UTC'den 3 saat ileride: 23.59 ve 00.00.
    await send(MEMBER, "2026-12-10T20:59:59Z", cost=1)
    await send(MEMBER, "2026-12-10T21:00:00Z", cost=10)

    body = await _summary(admin_client, "2026-12-10", "2026-12-11")

    assert [day["total_cost"] for day in body["days"]] == [1, 10]
    assert (await _summary(admin_client, "2026-12-11", "2026-12-11"))["totals"]["total_cost"] == 10


async def test_modeller_pahalidan_ucuza_doner_modelsiz_hata_ayri_satirdadir(
    admin_client: AsyncClient, send: Send
) -> None:
    await send(MEMBER, model_id=LUNA, cost=100)
    await send(MEMBER, "2026-12-11T09:00:00Z", model_id=LUNA, cost=100)
    await send(TRIAL, model_id=TERRA, cost=900)
    await send(FAILED, model_id=None, cost=0, platform_cost=0, cost_notes=[])

    body = await _summary(admin_client, "2026-12-10", "2026-12-11")

    assert [(m["model_id"], m["request_count"], m["total_cost"]) for m in body["models"]] == [
        (TERRA, 1, 900),
        (LUNA, 2, 200),
        (None, 1, 0),
    ]


async def test_istenmeyen_modeller_hicbir_toplama_girmez(
    admin_client: AsyncClient, send: Send
) -> None:
    fake, other_fake = str(uuid.uuid4()), str(uuid.uuid4())
    await send(MEMBER, model_id=LUNA, cost=100, platform_cost=0, cost_notes=[])
    await send(MEMBER, model_id=fake, cost=5_000)
    await send(FAILED, model_id=fake, cost=0, platform_cost=0, cost_notes=["cost_unknown"])
    await send(TRIED, model_id=other_fake, cost=7_000)
    # Modeli belli olmayan hata kalır.
    await send(FAILED, model_id=None, cost=0, platform_cost=0, cost_notes=[])

    params = {"from": "2026-12-10", "to": "2026-12-10", "exclude_model_id": [fake, other_fake]}
    body = (await admin_client.get(URL, params=params)).json()

    assert [model["model_id"] for model in body["models"]] == [LUNA, None]
    for part in (body["totals"], body["days"][0]):
        assert (part["request_count"], part["failed_count"], part["admin_count"]) == (2, 1, 0)
        assert (part["total_cost"], part["unknown_cost_count"]) == (100, 0)


async def test_ozet_ham_kayitlarin_toplamidir(
    admin_client: AsyncClient, send: Send, engine: AsyncEngine, make_event: Callable[..., bytes]
) -> None:
    leaver, space = str(uuid.uuid4()), str(uuid.uuid4())
    await send(MEMBER, model_id=LUNA, user_id=leaver, workspace_id=space)
    await send(MEMBER, "2026-12-10T21:30:00Z", model_id=TERRA)
    await send("message.completed.v1/valid-member-web-search", model_id=TERRA)
    await send(TRIAL, model_id=LUNA, usage_estimated=True, cost_notes=["counted_text"])
    await send(FAILED, model_id=None)
    await send(TRIED, model_id=TERRA)
    await send(TRY_TIMEOUT, model_id=TERRA)
    await send("user.deleted.v1/valid", user_id=leaver, workspace_ids=[space])
    # Silmeden sonra gelen kayıt.
    await send(FAILED, model_id=LUNA, user_id=leaver, workspace_id=space)

    body = await _summary(admin_client, "2026-12-09", "2026-12-12")

    async with engine.connect() as connection:
        rows = (await connection.execute(select(usage_records))).all()
    assert len(rows) == 8
    expected = _totals(rows)
    assert body["totals"] == expected
    for day in body["days"]:
        of_day = [row for row in rows if _istanbul_day(row.occurred_at) == day["date"]]
        assert day == {"date": day["date"], **_totals(of_day)}
    for model in body["models"]:
        of_model = [row for row in rows if _text(row.model_id) == model["model_id"]]
        assert model == {"model_id": model["model_id"], **_totals(of_model)}
    assert sum(model["total_cost"] for model in body["models"]) == expected["total_cost"]


def _totals(rows: Sequence[Any]) -> dict[str, int]:
    """Sözleşmedeki toplamlar, özet tablosuna bakmadan ham kayıtlardan."""
    users = [row for row in rows if row.source != "admin"]
    tries = [row for row in rows if row.source == "admin"]
    return {
        "request_count": len(users),
        "failed_count": sum(row.status == "failed" for row in users),
        "admin_count": len(tries),
        "media_count": sum(row.source == "media" and row.status == "completed" for row in users),
        "input_tokens": sum(row.input_tokens or 0 for row in rows),
        "output_tokens": sum(row.output_tokens or 0 for row in rows),
        "total_cost": sum(row.cost for row in rows),
        "platform_cost": sum(row.platform_cost for row in rows),
        "estimated_cost": sum(row.estimated_cost for row in rows),
        "admin_cost": sum(row.cost for row in tries),
        "unknown_cost_count": sum("cost_unknown" in row.cost_notes for row in rows),
        "web_search_calls": sum(row.web_search_calls for row in rows),
        "web_search_cost": sum(row.web_search_cost for row in rows),
        **_cache_totals(users),
    }


def _cache_totals(users: Sequence[Any]) -> dict[str, int]:
    known = [row for row in users if row.cached_input_tokens is not None]
    known = [row for row in known if not row.usage_estimated]
    return {
        "cacheable_input_tokens": sum(row.input_tokens for row in known),
        "cached_input_tokens": sum(row.cached_input_tokens for row in known),
        "cache_write_tokens": sum(row.cache_write_tokens for row in known),
        "cache_saving": sum(_saving(row) for row in known),
    }


def _saving(row: Any) -> int:
    prices = (row.cache_read_per_mtok, row.cache_write_per_mtok)
    read, write = (row.input_per_mtok if price is None else price for price in prices)
    paid = row.cached_input_tokens * read + row.cache_write_tokens * write
    tokens = row.cached_input_tokens + row.cache_write_tokens
    return int((tokens * row.input_per_mtok - paid) // 1_000_000)


CACHE_PRICES = {
    "input_per_mtok": 200_000_000,
    "cache_read_per_mtok": 10_000_000,
    "cache_write_per_mtok": 250_000_000,
}


async def _cache(client: AsyncClient) -> tuple[int, int, int, int]:
    totals = (await _summary(client, "2026-12-10", "2026-12-10"))["totals"]
    return (
        totals["cacheable_input_tokens"],
        totals["cached_input_tokens"],
        totals["cache_write_tokens"],
        totals["cache_saving"],
    )


async def test_onbellek_kazanci_okunandan_yazilanin_farkini_dusurur(
    admin_client: AsyncClient, send: Send
) -> None:
    tokens = {"input_tokens": 5_000, "cached_input_tokens": 0, "cache_write_tokens": 4_000}
    await send(MEMBER, model_id=LUNA, **tokens, **CACHE_PRICES)
    # Yalnızca yazıldı: 4.000 token'ın her biri 50 birim pahalı.
    assert await _cache(admin_client) == (5_000, 0, 4_000, -200_000)

    tokens = {"input_tokens": 5_000, "cached_input_tokens": 4_000, "cache_write_tokens": 0}
    await send(MEMBER, model_id=LUNA, **tokens, **CACHE_PRICES)
    # Okunan 4.000 token'ın her biri 190 birim ucuz: 760.000 - 200.000.
    assert await _cache(admin_client) == (10_000, 4_000, 4_000, 560_000)


async def test_onbellek_fiyati_yoksa_kazanc_cikmaz(admin_client: AsyncClient, send: Send) -> None:
    tokens = {"input_tokens": 5_000, "cached_input_tokens": 4_000, "cache_write_tokens": 500}
    prices = {"cache_read_per_mtok": None, "cache_write_per_mtok": None}
    await send(MEMBER, model_id=LUNA, **tokens, **prices)

    assert await _cache(admin_client) == (5_000, 4_000, 500, 0)


async def test_tahmini_sayilar_ve_yonetici_denemeleri_onbellek_oranina_girmez(
    admin_client: AsyncClient, send: Send
) -> None:
    await send(MEMBER, model_id=LUNA, usage_estimated=True, cost_notes=["counted_text"])
    await send(FAILED, model_id=LUNA)
    await send(TRIED, model_id=LUNA)
    await send("media.completed.v1/valid-image", model_id=LUNA)

    assert await _cache(admin_client) == (0, 0, 0, 0)


def _istanbul_day(moment: datetime) -> str:
    return moment.astimezone(ZoneInfo("Europe/Istanbul")).date().isoformat()


def _text(model_id: uuid.UUID | None) -> str | None:
    return None if model_id is None else str(model_id)


async def test_son_kaydin_zamani_secilen_araliga_bagli_degildir(
    admin_client: AsyncClient, send: Send
) -> None:
    empty = await _summary(admin_client, "2026-12-10", "2026-12-10")
    await send(MEMBER, "2026-12-10T09:00:00Z")
    await send(TRIED, "2026-12-10T10:00:00Z")

    body = await _summary(admin_client, "2026-01-01", "2026-01-01")

    assert (empty["last_record_at"], empty["models"]) == (None, [])
    assert datetime.fromisoformat(body["last_record_at"]) == datetime.fromisoformat(
        "2026-12-10T10:00:00Z"
    )
    assert body["totals"]["total_cost"] == 0


async def test_aralik_en_fazla_92_gundur(admin_client: AsyncClient) -> None:
    # 1 Ekim - 31 Aralık 92 gündür.
    assert len((await _summary(admin_client, "2026-10-01", "2026-12-31"))["days"]) == 92


@pytest.mark.parametrize(
    ("params", "field", "code"),
    [
        ({"from": "2026-09-30", "to": "2026-12-31"}, "from", "invalid"),
        ({"from": "2026-12-11", "to": "2026-12-10"}, "from", "invalid"),
        ({"from": "dün", "to": "2026-12-10"}, "from", "invalid_format"),
        ({"from": "2026-12-10"}, "to", "required"),
        (
            {"from": "2026-12-10", "to": "2026-12-10", "exclude_model_id": "x"},
            "exclude_model_id[0]",
            "invalid_format",
        ),
    ],
)
async def test_gecersiz_aralik_reddedilir(
    admin_client: AsyncClient, params: dict[str, str], field: str, code: str
) -> None:
    response = await admin_client.get(URL, params=params)

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
    assert response.json()["errors"] == [{"field": field, "code": code}]


async def test_admin_olmayan_okuyamaz(
    sign_in: Callable[..., AbstractAsyncContextManager[AsyncClient]],
) -> None:
    async with sign_in("user") as client:
        response = await client.get(URL, params={"from": "2026-12-10", "to": "2026-12-10"})
        assert (response.status_code, response.json()["code"]) == (403, "forbidden")

        client.headers.pop("Authorization")
        response = await client.get(URL, params={"from": "2026-12-10", "to": "2026-12-10"})
        assert (response.status_code, response.json()["code"]) == (401, "unauthenticated")
