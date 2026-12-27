"""Aylık planların yönetici uçları: gerçek uygulama ve PostgreSQL ile."""

import asyncio
import uuid
from typing import Any

import pytest
from httpx2 import AsyncClient

pytestmark = pytest.mark.anyio

URL = "/v1/admin/billing/plans"
LOGS = "/v1/admin/billing/audit-logs"


def plan(**changes: Any) -> dict[str, Any]:
    return {
        "name": "Temel",
        "price_usd_cents": 1000,
        "millicredits": 6_000_000,
        "features": [],
        "is_active": False,
        "credits_per_usd": 1000,
    } | changes


async def add(admin: AsyncClient, **changes: Any) -> dict[str, Any]:
    answer = await admin.post(URL, json=plan(**changes))
    assert answer.status_code == 201, answer.text
    created: dict[str, Any] = answer.json()
    return created


async def test_planlar_ucuzdan_pahaliya_oranla_birlikte_gelir(admin: AsyncClient) -> None:
    pro = await add(admin, name="  Pro ", price_usd_cents=2000, features=["image"])
    basic = await add(admin)

    assert pro["name"] == "Pro"
    assert (await admin.get(URL)).json() == {"items": [basic, pro], "credits_per_usd": 1000}


async def test_plan_degisir_ve_iki_islem_de_kayda_yazilir(admin: AsyncClient) -> None:
    old = await add(admin)
    body = plan(price_usd_cents=1200, is_active=True, updated_at=old["updated_at"])

    answer = await admin.put(f"{URL}/{old['id']}", json=body)

    assert answer.status_code == 200
    changed = {"price_usd_cents": 1200, "is_active": True}
    assert answer.json() == old | changed | {"updated_at": answer.json()["updated_at"]}
    assert (await admin.get(URL)).json()["items"] == [answer.json()]
    updated, created = (await admin.get(LOGS, params={"topic": "plans"})).json()["items"]
    assert (created["action"], created["target_id"]) == ("plan.created", old["id"])
    assert (updated["action"], updated["before"], updated["after"]) == (
        "plan.updated",
        {"price_usd_cents": 1000, "is_active": False},
        changed,
    )


async def test_baskasinin_degistirdigi_plan_ezilmez(admin: AsyncClient) -> None:
    old = await add(admin)
    url = f"{URL}/{old['id']}"
    bodies = [plan(price_usd_cents=price, updated_at=old["updated_at"]) for price in (1100, 1200)]

    answers = await asyncio.gather(*(admin.put(url, json=body) for body in bodies))

    assert sorted(answer.status_code for answer in answers) == [200, 409]
    [refused] = [answer for answer in answers if answer.status_code == 409]
    [accepted] = [answer for answer in answers if answer.status_code == 200]
    assert refused.json()["code"] == "plan_changed"
    assert (await admin.get(URL)).json()["items"] == [accepted.json()]


async def test_ayni_istek_tekrar_gelince_hata_vermez(admin: AsyncClient) -> None:
    old = await add(admin)
    body = plan(name="Başlangıç", updated_at=old["updated_at"])

    first = await admin.put(f"{URL}/{old['id']}", json=body)
    second = await admin.put(f"{URL}/{old['id']}", json=body)

    assert (second.status_code, second.json()) == (200, first.json())
    assert len((await admin.get(LOGS)).json()["items"]) == 2


async def test_ayni_adla_ikinci_plan_olmaz(admin: AsyncClient) -> None:
    await add(admin)
    pro = await add(admin, name="Pro")

    again = await admin.post(URL, json=plan())
    renamed = await admin.put(f"{URL}/{pro['id']}", json=plan(updated_at=pro["updated_at"]))

    assert [(one.status_code, one.json()["code"]) for one in (again, renamed)] == [
        (409, "plan_name_taken")
    ] * 2
    assert [one["name"] for one in (await admin.get(URL)).json()["items"]] == ["Pro", "Temel"]


async def test_kredisi_fiyatini_asan_plan_satisa_acilamaz(admin: AsyncClient) -> None:
    # 10 dolara 10 dolarlık kredi. Satışa kapalı taslak olarak durabilir.
    old = await add(admin, millicredits=10_000_000)
    body = plan(millicredits=10_000_000, is_active=True, updated_at=old["updated_at"])

    for answer in (
        await admin.put(f"{URL}/{old['id']}", json=body),
        await admin.post(URL, json=plan(name="Yeni", millicredits=10_000_000, is_active=True)),
    ):
        assert (answer.status_code, answer.json()["code"]) == (422, "credits_exceed_price")

    assert (await admin.get(URL)).json()["items"] == [old]
    assert (await add(admin, name="Ucuz", millicredits=9_999_999, is_active=True))["is_active"]


async def test_oran_degistiyse_yazilan_kredi_kaydedilmez(admin: AsyncClient) -> None:
    old = await add(admin)
    await admin.put("/v1/admin/billing/credit-rate", json={"credits_per_usd": 2000})

    for answer in (
        await admin.post(URL, json=plan(name="Yeni")),
        await admin.put(f"{URL}/{old['id']}", json=plan(name="Yeni", updated_at=old["updated_at"])),
    ):
        assert (answer.status_code, answer.json()["code"]) == (409, "credit_rate_changed")

    # Planın kredisinin değeri oranla değişmez.
    assert (await admin.get(URL)).json() == {"items": [old], "credits_per_usd": 2000}


@pytest.mark.parametrize(
    "wrong",
    [
        {"name": "  "},
        {"name": "a" * 51},
        {"price_usd_cents": 0},
        {"price_usd_cents": 100_001},
        {"price_usd_cents": 9.5},
        {"millicredits": 0},
        {"millicredits": 1_000_000_001},
        {"features": ["video"]},
        {"features": ["image", "image"]},
        {"is_active": None},
        {"credits_per_usd": 1500},
    ],
)
async def test_gecersiz_plan_kaydedilmez(admin: AsyncClient, wrong: dict[str, Any]) -> None:
    assert (await admin.post(URL, json=plan(**wrong))).status_code == 422
    assert (await admin.get(URL)).json()["items"] == []


async def test_olmayan_plan_degismez(admin: AsyncClient) -> None:
    body = plan(updated_at="2026-12-27T10:00:00Z")
    assert (await admin.put(f"{URL}/{uuid.uuid4()}", json=body)).status_code == 404


async def test_yonetici_olmayan_goremez_ve_degistiremez(member: AsyncClient) -> None:
    assert (await member.get(URL)).status_code == 403
    assert (await member.post(URL, json=plan())).status_code == 403
    body = plan(updated_at="2026-12-27T10:00:00Z")
    assert (await member.put(f"{URL}/{uuid.uuid4()}", json=body)).status_code == 403
