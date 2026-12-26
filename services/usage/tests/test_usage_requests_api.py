"""GET /v1/admin/usage/requests: gerçek uygulama ve PostgreSQL ile.

Kayıtlar olaylarla yazılır, yani canlıda izledikleri yoldan gelirler.
"""

import base64
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Any

import pytest
from httpx2 import AsyncClient

pytestmark = pytest.mark.anyio

URL = "/v1/admin/usage/requests"
MEMBER = "message.completed.v1/valid-member-auto"
TRIAL = "message.completed.v1/valid-trial"
FAILED = "message.failed.v1/valid-member-after-fallback"
TRIED = "model.tried.v1/valid-answered"
LUNA, TERRA, SOL = (str(uuid.UUID(int=number)) for number in (1, 2, 3))
DAY = {"from": "2026-12-10", "to": "2026-12-10"}

type Send = Callable[..., Any]


async def _page(client: AsyncClient, **params: Any) -> dict[str, Any]:
    response = await client.get(URL, params=DAY | params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def _costs(client: AsyncClient, **params: Any) -> list[int]:
    """Testler kayıtları tutarlarından tanır, çünkü cevapta mesaj kimliği yok."""
    return [item["cost"] for item in (await _page(client, **params))["items"]]


async def test_kayit_sozlesmedeki_alanlarla_doner(admin_client: AsyncClient, send: Send) -> None:
    user, space, message = (str(uuid.uuid4()) for _ in range(3))
    await send(
        MEMBER,
        "2026-12-10T09:00:00Z",
        user_id=user,
        workspace_id=space,
        message_id=message,
        model_id=TERRA,
        fallback_from_model_id=LUNA,
        fallback_from_cost=70,
        selection_mode="manual",
        requested_model_id=LUNA,
        finish_reason="stop",
        reasoning_effort="low",
        latency_ms=1_500,
        input_tokens=100,
        cached_input_tokens=40,
        cache_write_tokens=10,
        output_tokens=50,
        reasoning_tokens=20,
        usage_estimated=False,
        cost=900,
        web_search_calls=2,
        web_search_cost=600,
        web_search_per_call=300,
        platform_cost=100,
        cost_notes=["failed_attempt"],
    )

    response = await admin_client.get(URL, params=DAY)

    (item,) = response.json()["items"]
    uuid.UUID(item.pop("id"))
    assert datetime.fromisoformat(item.pop("occurred_at")) == datetime.fromisoformat(
        "2026-12-10T09:00:00Z"
    )
    assert item == {
        "source": "chat",
        "origin": "member",
        "status": "completed",
        "error_code": None,
        "finish_reason": "stop",
        "model_id": TERRA,
        "requested_model_id": LUNA,
        "fallback_from_model_id": LUNA,
        "fallback_from_cost": 70,
        "selection_mode": "manual",
        "reasoning_effort": "low",
        "latency_ms": 1_500,
        "input_tokens": 100,
        "cached_input_tokens": 40,
        "cache_write_tokens": 10,
        "output_tokens": 50,
        "reasoning_tokens": 20,
        "usage_estimated": False,
        # Olayda cevabın tutarı ile platformun ek gideri ayrı yazar, kayıtta cost ikisinin toplamı.
        "cost": 1_000,
        "platform_cost": 100,
        "estimated_cost": 100,
        "web_search_calls": 2,
        "web_search_cost": 600,
        "cost_notes": ["failed_attempt"],
    }
    # Kimin hangi mesajı yazdığı hiçbir alanda görünmez.
    assert not [secret for secret in (user, space, message) if secret in response.text]


async def test_gun_istanbulda_gece_yarisi_degisir(admin_client: AsyncClient, send: Send) -> None:
    # İstanbul UTC'den 3 saat ileride. 10 Aralık, UTC'de 9 Aralık 21.00'de başlar.
    await send(MEMBER, "2026-12-09T20:59:59.999999Z", cost=1)
    await send(MEMBER, "2026-12-09T21:00:00Z", cost=2)
    await send(MEMBER, "2026-12-10T20:59:59.999999Z", cost=3)
    await send(MEMBER, "2026-12-10T21:00:00Z", cost=4)

    assert await _costs(admin_client) == [3, 2]


async def test_kisi_turu_dogru_yazilir_ve_suzulur(admin_client: AsyncClient, send: Send) -> None:
    leaver, space = str(uuid.uuid4()), str(uuid.uuid4())
    await send(MEMBER, "2026-12-10T09:01:00Z", cost=1, user_id=leaver, workspace_id=space)
    await send("user.deleted.v1/valid", user_id=leaver, workspace_ids=[space])
    await send(MEMBER, "2026-12-10T09:02:00Z", cost=2)
    await send(TRIAL, "2026-12-10T09:03:00Z", cost=3)
    await send(TRIED, "2026-12-10T09:04:00Z", cost=4)
    await send(TRIED, "2026-12-10T09:05:00Z", cost=5, purpose="eval")
    await send(TRIED, "2026-12-10T09:06:00Z", cost=6, purpose="route")
    await send(TRIED, "2026-12-10T09:07:00Z", cost=7, purpose="summary")

    items = (await _page(admin_client))["items"]

    assert [(item["cost"], item["origin"]) for item in items] == [
        (7, "summary"),
        (6, "route"),
        (5, "eval"),
        (4, "admin"),
        (3, "trial"),
        (2, "member"),
        (1, "deleted"),
    ]
    assert await _costs(admin_client, origin="deleted") == [1]
    assert await _costs(admin_client, origin="admin") == [4]
    assert await _costs(admin_client, origin="eval") == [5]
    assert await _costs(admin_client, origin="route") == [6]
    assert await _costs(admin_client, origin="summary") == [7]
    assert await _costs(admin_client, origin=["member", "trial", "deleted"]) == [3, 2, 1]


async def test_model_sonuc_ve_not_suzgecleri_birlikte_calisir(
    admin_client: AsyncClient, send: Send
) -> None:
    note = {"cost_notes": ["failed_attempt", "cost_unknown"]}
    await send(MEMBER, "2026-12-10T09:01:00Z", model_id=LUNA, cost=1)
    await send(MEMBER, "2026-12-10T09:02:00Z", model_id=TERRA, cost=2, **note)
    await send(FAILED, "2026-12-10T09:03:00Z", model_id=TERRA, cost=3, platform_cost=0, **note)
    # İlk model ücret almadıysa istek yalnızca yedeğin listesindedir.
    await send(
        FAILED,
        "2026-12-10T09:04:00Z",
        model_id=SOL,
        fallback_from_model_id=TERRA,
        cost=4,
        platform_cost=0,
        cost_notes=[],
    )

    assert await _costs(admin_client, model_id=TERRA) == [3, 2]
    assert await _costs(admin_client, status="failed") == [4, 3]
    assert await _costs(admin_client, cost_note="cost_unknown") == [3, 2]
    both = {"model_id": TERRA, "status": "completed", "cost_note": "failed_attempt"}
    assert await _costs(admin_client, **both) == [2]


async def test_ilk_model_ucret_aldiysa_istek_onun_listesinde_de_cikar(
    admin_client: AsyncClient, send: Send
) -> None:
    fallback = {"fallback_from_model_id": LUNA, "platform_cost": 5, "cost_notes": []}
    await send(MEMBER, model_id=TERRA, cost=10, fallback_from_cost=5, **fallback)

    for model in (LUNA, TERRA):
        assert await _costs(admin_client, model_id=model) == [15]
    assert await _costs(admin_client, model_id=SOL) == []


async def test_istenmeyen_modellerin_kayitlari_listelenmez(
    admin_client: AsyncClient, send: Send
) -> None:
    await send(MEMBER, model_id=LUNA, cost=1)
    await send(MEMBER, model_id=TERRA, cost=2)
    await send(MEMBER, model_id=SOL, cost=3)
    await send(FAILED, model_id=None, cost=0, platform_cost=0, cost_notes=[])

    assert sorted(await _costs(admin_client, exclude_model_id=[TERRA, SOL])) == [0, 1]


async def test_sayfalarda_kayit_atlanmaz_ve_tekrar_etmez(
    admin_client: AsyncClient, send: Send
) -> None:
    # Beşi aynı anda biter: sayfa sınırı onların arasına düşer.
    for cost in (1, 2, 3, 4, 5):
        await send(MEMBER, "2026-12-10T09:00:00.123456Z", cost=cost)
    await send(MEMBER, "2026-12-10T08:00:00Z", cost=6)
    await send(TRIED, "2026-12-10T08:30:00Z", cost=7)

    first = await _page(admin_client, limit=2, origin="member")
    # Gezinirken gelen yeni kayıt sonraki sayfaları kaydırmaz.
    await send(MEMBER, "2026-12-10T10:00:00Z", cost=8)
    second = await _page(admin_client, limit=2, origin="member", cursor=first["next_cursor"])
    third = await _page(admin_client, limit=2, origin="member", cursor=second["next_cursor"])

    pages = [[item["cost"] for item in page["items"]] for page in (first, second, third)]
    assert [len(page) for page in pages] == [2, 2, 2]
    assert sorted(cost for page in pages for cost in page) == [1, 2, 3, 4, 5, 6]
    assert pages[2][-1] == 6
    assert third["next_cursor"] is None


async def test_kayit_yoksa_bos_liste_doner(admin_client: AsyncClient) -> None:
    assert await _page(admin_client) == {"items": [], "next_cursor": None}


async def test_liste_ozetle_ayni_sayilari_verir(admin_client: AsyncClient, send: Send) -> None:
    await send(MEMBER, "2026-12-10T20:59:59Z", cost=10)
    await send(TRIAL, cost=20)
    await send(FAILED, cost=30, platform_cost=5)
    await send(TRIED, cost=40)
    await send(MEMBER, "2026-12-10T21:00:00Z", cost=1_000)

    items = (await _page(admin_client))["items"]
    response = await admin_client.get("/v1/admin/usage/summary", params=DAY)
    totals = response.json()["totals"]
    failed = await _costs(admin_client, status="failed", origin=["member", "trial", "deleted"])

    assert sum(item["cost"] for item in items) == totals["total_cost"] == 105
    assert len(items) == totals["request_count"] + totals["admin_count"] == 4
    assert len(failed) == totals["failed_count"] == 1


def _cursor(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode()


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"from": "2026-12-11"}, "from"),
        ({"from": "2026-09-01"}, "from"),
        ({"from": "9999-12-31", "to": "9999-12-31"}, "from"),
        ({"model_id": "luna"}, "model_id"),
        ({"status": "cancelled"}, "status"),
        ({"cost_note": "yok"}, "cost_note"),
        ({"limit": 101}, "limit"),
        ({"cursor": "bozuk"}, "cursor"),
        ({"cursor": _cursor(f"occurred:2026-12-10T09:00:00|{uuid.UUID(int=1)}")}, "cursor"),
        ({"cursor": _cursor(f"updated:2026-12-10T09:00:00Z|{uuid.UUID(int=1)}")}, "cursor"),
    ],
)
async def test_gecersiz_istek_reddedilir(
    admin_client: AsyncClient, params: dict[str, Any], field: str
) -> None:
    response = await admin_client.get(URL, params=DAY | params)

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
    assert [error["field"] for error in response.json()["errors"]] == [field]


async def test_bilinmeyen_kisi_turu_reddedilir(admin_client: AsyncClient) -> None:
    response = await admin_client.get(URL, params=DAY | {"origin": ["member", "misafir"]})

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")


async def test_admin_olmayan_okuyamaz(
    sign_in: Callable[..., AbstractAsyncContextManager[AsyncClient]],
) -> None:
    async with sign_in("user") as client:
        response = await client.get(URL, params=DAY)
        assert (response.status_code, response.json()["code"]) == (403, "forbidden")

        client.headers.pop("Authorization")
        response = await client.get(URL, params=DAY)
        assert (response.status_code, response.json()["code"]) == (401, "unauthenticated")
