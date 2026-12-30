"""Günlük sınırların yönetici uçları: gerçek uygulama ve PostgreSQL ile."""

import asyncio
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from httpx2 import AsyncClient, Response
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncEngine

import billing_service
from billing_service.adapters.audit_topics import AUDIT_TOPICS
from billing_service.adapters.tables import daily_spending
from billing_service.domain.daily_spending import spending_day

pytestmark = pytest.mark.anyio

URL = "/v1/admin/billing/spending-limits"
PACKAGE = Path(billing_service.__file__).parent
LOGS = "/v1/admin/billing/audit-logs"
LIMITS = {"total_limit_cost": 5_000, "free_limit_cost": 2_000, "free_workspace_limit_cost": 100}


async def _set(admin: AsyncClient, **changes: Any) -> Response:
    """Sınırları okuyup hemen değiştirir."""
    seen = (await admin.get(URL)).json()["updated_at"]
    return await admin.put(URL, json=LIMITS | {"updated_at": seen} | changes)


async def _logs(admin: AsyncClient) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = (await admin.get(LOGS)).json()["items"]
    return items


async def test_bugun_hic_is_yoksa_sayac_sifir_gorunur(admin: AsyncClient) -> None:
    await _set(admin)

    body = (await admin.get(URL)).json()

    today = spending_day(datetime.now(UTC))
    resets_at = datetime.fromisoformat(body.pop("resets_at"))
    assert datetime.fromisoformat(body.pop("updated_at")) <= datetime.now(UTC)
    assert resets_at > datetime.now(UTC)
    assert resets_at.isoformat().endswith("T00:00:00+03:00")
    assert body == {
        "day": today.isoformat(),
        "total": {"limit_cost": 5_000, "spent_cost": 0, "reserved_cost": 0},
        "free": {"limit_cost": 2_000, "spent_cost": 0, "reserved_cost": 0},
        "free_guest_spent_cost": 0,
        "free_workspace_limit_cost": 100,
        "max_open_answers": 20,
        "workspace_share_percent": 100,
    }


async def test_bugunun_sayaci_kendi_alaninda_gorunur(
    admin: AsyncClient, engine: AsyncEngine
) -> None:
    amounts = {
        "total_spent_cost": 50,
        "total_reserved_cost": 40,
        "free_spent_cost": 30,
        "free_reserved_cost": 20,
        "free_guest_spent_cost": 10,
    }
    async with engine.begin() as connection:
        day = spending_day(datetime.now(UTC))
        await connection.execute(insert(daily_spending).values(day=day, **amounts))

    body = (await _set(admin)).json()

    assert body["total"] == {"limit_cost": 5_000, "spent_cost": 50, "reserved_cost": 40}
    assert body["free"] == {"limit_cost": 2_000, "spent_cost": 30, "reserved_cost": 20}
    assert body["free_guest_spent_cost"] == 10


async def test_yeni_sinir_sonraki_mesajda_gecerli(admin: AsyncClient, chat: AsyncClient) -> None:
    async def ask() -> int:
        body = {
            "source": "chat",
            "ref_id": str(uuid.uuid4()),
            "workspace_id": None,
            "trial_session_id": str(uuid.uuid4()),
            "kind": None,
            "estimated_cost": 1,
            "max_duration_seconds": 300,
        }
        return (await chat.post("/internal/reservations", json=body)).status_code

    await _set(admin, free_limit_cost=0, free_workspace_limit_cost=0)
    assert await ask() == 429
    await _set(admin)
    assert await ask() == 200


async def test_degisiklik_denetim_kaydina_yazilir(admin: AsyncClient) -> None:
    await _set(admin)
    await _set(admin, total_limit_cost=9_000)
    await _set(admin, total_limit_cost=9_000)

    logs = await _logs(admin)

    # Üçüncü istek bir şey değiştirmedi.
    assert len(logs) == 2
    assert logs[0]["action"] == "spending_limits.updated"
    assert logs[0]["before"] == {"total_limit_cost": 5_000}
    assert logs[0]["after"] == {"total_limit_cost": 9_000}


async def test_o_arada_degisen_sinirin_ustune_yazilmaz(admin: AsyncClient) -> None:
    seen = (await _set(admin)).json()["updated_at"]
    await _set(admin, total_limit_cost=9_000)

    late = await admin.put(URL, json=LIMITS | {"free_limit_cost": 3_000, "updated_at": seen})

    assert (late.status_code, late.json()["code"]) == (409, "spending_limits_changed")
    body = (await admin.get(URL)).json()
    assert (body["total"]["limit_cost"], body["free"]["limit_cost"]) == (9_000, 2_000)
    assert len(await _logs(admin)) == 2


async def test_cevabi_kaybolan_istek_tekrar_gelince_hata_almaz(admin: AsyncClient) -> None:
    seen = (await _set(admin)).json()["updated_at"]
    request = LIMITS | {"total_limit_cost": 9_000, "updated_at": seen}

    first = await admin.put(URL, json=request)
    second = await admin.put(URL, json=request)

    assert (first.status_code, second.status_code) == (200, 200)
    assert first.json() == second.json()
    assert len(await _logs(admin)) == 2


async def test_gunun_harcamasi_sinirlari_degismis_saydirmaz(
    admin: AsyncClient, engine: AsyncEngine
) -> None:
    seen = (await _set(admin)).json()["updated_at"]
    async with engine.begin() as connection:
        day = spending_day(datetime.now(UTC))
        await connection.execute(insert(daily_spending).values(day=day, total_spent_cost=50))

    answer = await admin.put(URL, json=LIMITS | {"total_limit_cost": 9_000, "updated_at": seen})

    assert answer.status_code == 200


async def test_ayni_anda_gelen_degisikliklerden_yalnizca_biri_gecer(admin: AsyncClient) -> None:
    seen = (await _set(admin)).json()["updated_at"]

    async def change(step: int) -> Response:
        limits = {"total_limit_cost": 6_000 + step, "updated_at": seen}
        return await admin.put(URL, json=LIMITS | limits)

    answers = await asyncio.gather(*(change(step) for step in range(8)))

    assert sorted(answer.status_code for answer in answers) == [200] + [409] * 7
    last = (await _logs(admin))[0]
    assert last["before"] == {"total_limit_cost": 5_000}
    assert (await admin.get(URL)).json()["total"]["limit_cost"] == last["after"]["total_limit_cost"]


async def test_gonderilmeyen_alan_siniri_oldugu_gibi_kalir(admin: AsyncClient) -> None:
    await _set(admin, max_open_answers=2, workspace_share_percent=25)

    body = (await _set(admin, total_limit_cost=6_000)).json()

    assert (body["max_open_answers"], body["workspace_share_percent"]) == (2, 25)


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"free_limit_cost": 5_001}, "free_limit_cost"),
        ({"free_workspace_limit_cost": 2_001}, "free_workspace_limit_cost"),
        ({"total_limit_cost": -1}, "total_limit_cost"),
        ({"total_limit_cost": 100_000_000_001}, "total_limit_cost"),
        ({"total_limit_cost": "5000"}, "total_limit_cost"),
        ({"max_open_answers": 0}, "max_open_answers"),
        ({"max_open_answers": 21}, "max_open_answers"),
        ({"workspace_share_percent": 9}, "workspace_share_percent"),
        ({"workspace_share_percent": 101}, "workspace_share_percent"),
        ({"updated_at": None}, "updated_at"),
        # Saat dilimi yazmayan zaman hangi an olduğunu söylemez.
        ({"updated_at": "2026-12-30T10:00:00"}, "updated_at"),
    ],
)
async def test_kurala_uymayan_sinir_kaydedilmez(
    admin: AsyncClient, changes: dict[str, Any], field: str
) -> None:
    await _set(admin)

    answer = await _set(admin, **changes)

    assert answer.status_code == 422
    assert [error["field"] for error in answer.json()["errors"]] == [field]
    assert (await admin.get(URL)).json()["total"]["limit_cost"] == 5_000


async def test_yonetici_olmayan_goremez_ve_degistiremez(member: AsyncClient) -> None:
    assert (await member.get(URL)).status_code == 403
    change = LIMITS | {"updated_at": datetime.now(UTC).isoformat()}
    assert (await member.put(URL, json=change)).status_code == 403


async def test_islem_gecmisi_konuya_gore_suzulur(admin: AsyncClient) -> None:
    await _set(admin)

    limits = (await admin.get(LOGS, params={"topic": "limits"})).json()["items"]
    credits_ = (await admin.get(LOGS, params={"topic": "credits"})).json()["items"]

    assert [item["action"] for item in limits] == ["spending_limits.updated"]
    assert credits_ == []


def test_her_islemin_bir_konusu_var() -> None:
    """Konusu yazılmayan işlem süzülmüş listede hiç görünmezdi."""
    source = "".join(path.read_text(encoding="utf-8") for path in PACKAGE.rglob("*.py"))
    subjects = "credit|credit_rate|plan|credit_pack|spending_limits|welcome_credit"
    written = set(re.findall(rf'"((?:{subjects})\.[a-z_]+)"', source))

    listed = [action for actions in AUDIT_TOPICS.values() for action in actions]
    assert sorted(written) == sorted(listed)
