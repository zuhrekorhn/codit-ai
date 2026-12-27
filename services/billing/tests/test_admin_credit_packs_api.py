"""Ek paketlerin yönetici uçları. Kuralların kendisi test_admin_plans_api.py'de denenir."""

import uuid
from typing import Any

import pytest
from httpx2 import AsyncClient

pytestmark = pytest.mark.anyio

URL = "/v1/admin/billing/credit-packs"
PACK = {
    "name": "Ek paket",
    "price_usd_cents": 1000,
    "millicredits": 6_000_000,
    "is_active": False,
    "credits_per_usd": 1000,
}


async def test_paket_eklenir_degisir_ve_kayda_yazilir(admin: AsyncClient) -> None:
    old = (await admin.post(URL, json=PACK)).json()
    body = PACK | {"is_active": True, "updated_at": old["updated_at"]}

    changed = await admin.put(f"{URL}/{old['id']}", json=body)

    assert changed.status_code == 200
    answer = (await admin.get(URL)).json()
    assert answer == {"items": [changed.json()], "credits_per_usd": 1000}
    assert (changed.json()["is_active"], "features" in changed.json()) == (True, False)
    # Paket planların arasına karışmaz.
    assert (await admin.get("/v1/admin/billing/plans")).json()["items"] == []
    logs = (await admin.get("/v1/admin/billing/audit-logs", params={"topic": "plans"})).json()
    assert [(log["action"], log["target_type"]) for log in logs["items"]] == [
        ("credit_pack.updated", "credit_pack"),
        ("credit_pack.created", "credit_pack"),
    ]


async def test_reddedilen_istegin_nedeni_paketin_adiyla_doner(admin: AsyncClient) -> None:
    old = (await admin.post(URL, json=PACK)).json()
    url = f"{URL}/{old['id']}"
    stale = {"updated_at": "2026-12-01T10:00:00Z"}
    loss: dict[str, Any] = {"name": "Yeni", "millicredits": 10_000_000, "is_active": True}

    answers = [
        await admin.post(URL, json=PACK),
        await admin.put(url, json=PACK | stale | {"price_usd_cents": 900}),
        await admin.post(URL, json=PACK | loss),
        await admin.post(URL, json=PACK | {"name": "Yeni", "credits_per_usd": 2000}),
        await admin.put(f"{URL}/{uuid.uuid4()}", json=PACK | stale),
    ]

    assert [(answer.status_code, answer.json()["code"]) for answer in answers] == [
        (409, "credit_pack_name_taken"),
        (409, "credit_pack_changed"),
        (422, "credits_exceed_price"),
        (409, "credit_rate_changed"),
        (404, "not_found"),
    ]
    assert (await admin.get(URL)).json()["items"] == [old]


async def test_yonetici_olmayan_goremez_ve_degistiremez(member: AsyncClient) -> None:
    assert (await member.get(URL)).status_code == 403
    assert (await member.post(URL, json=PACK)).status_code == 403
    body = PACK | {"updated_at": "2026-12-27T10:00:00Z"}
    assert (await member.put(f"{URL}/{uuid.uuid4()}", json=body)).status_code == 403
