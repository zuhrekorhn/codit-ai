"""Günün harcama sayacı: rezerv, iptal ve olaydan sonra gerçek PostgreSQL'de."""

import asyncio
import json
import random
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from codit_platform.consumer import Outcome, process_event
from codit_platform.db import create_engine
from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.message_events import settle_message
from billing_service.adapters.reservations import SqlReservations
from billing_service.adapters.tables import (
    credit_grants,
    credit_reservations,
    daily_spending,
    processed_events,
    spendings,
)
from billing_service.domain.daily_spending import spending_day
from billing_service.domain.reservation import ReservationRequest

pytestmark = pytest.mark.anyio

PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"
EXAMPLES = Path(__file__).parents[3] / "contracts" / "events" / "examples"
HANDLERS = {
    ("message.completed", 1): settle_message,
    ("message.failed", 1): settle_message,
}
WORKSPACE = uuid.UUID("018f0000-0000-7000-8000-000000000002")
TRIAL = uuid.UUID("018f0000-0000-7000-8000-000000000003")
ESTIMATE = 1_000
EMPTY = {
    "total_spent_cost": 0,
    "total_reserved_cost": 0,
    "free_spent_cost": 0,
    "free_reserved_cost": 0,
    "free_guest_spent_cost": 0,
}


def _owner(*, is_guest: bool) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    return (None, TRIAL) if is_guest else (WORKSPACE, None)


async def _open(
    engine: AsyncEngine, *, is_guest: bool = False, ref_id: uuid.UUID | None = None
) -> uuid.UUID:
    ref_id = ref_id or uuid.uuid4()
    request = ReservationRequest("chat", ref_id, *_owner(is_guest=is_guest), None, ESTIMATE, 300)
    await SqlReservations(engine).open(request)
    return ref_id


async def _finish(
    engine: AsyncEngine, ref_id: uuid.UUID, kind: str = "completed", **payload: Any
) -> None:
    folder = EXAMPLES / f"message.{kind}.v1"
    event = json.loads(sorted(folder.glob("valid-member*.json"))[0].read_text(encoding="utf-8"))
    event["event_id"] = str(uuid.uuid4())
    event["payload"] |= {
        "message_id": str(ref_id),
        "workspace_id": str(WORKSPACE),
        "platform_cost": 0,
        "cost_notes": [],
        **payload,
    }
    body = json.dumps(event).encode()
    assert await process_event(engine, processed_events, body, {}, HANDLERS) is Outcome.ACK


async def _finish_guest(
    engine: AsyncEngine, ref_id: uuid.UUID, kind: str = "completed", **payload: Any
) -> None:
    guest = {"workspace_id": None, "trial_session_id": str(TRIAL), "reservation_id": None}
    await _finish(engine, ref_id, kind, **guest, **payload)


async def _give_paid_credit(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            insert(credit_grants).values(
                workspace_id=WORKSPACE, source="adjustment", amount_millicredits=1_000_000
            )
        )


async def _days(engine: AsyncEngine) -> dict[date, dict[str, int]]:
    async with engine.connect() as connection:
        rows = (await connection.execute(select(daily_spending))).mappings().all()
    return {row["day"]: {k: v for k, v in row.items() if k != "day"} for row in rows}


async def _today(engine: AsyncEngine) -> dict[str, int]:
    """Yalnızca sıfırdan farklı sayaçlar."""
    [counters] = (await _days(engine)).values()
    return {name: value for name, value in counters.items() if value}


async def _sums(engine: AsyncEngine) -> dict[str, int]:
    """Sayacın olması gereken hali, işlerden toplanmış."""
    async with engine.connect() as connection:
        jobs = (await connection.execute(select(spendings))).all()
    spent = [job for job in jobs if job.status == "reported"]
    held = [job for job in jobs if job.status == "open"]
    return {
        "total_spent_cost": sum(job.counted_cost for job in spent),
        "total_reserved_cost": sum(job.estimated_cost for job in held),
        "free_spent_cost": sum(job.counted_cost for job in spent if job.is_free),
        "free_reserved_cost": sum(job.estimated_cost for job in held if job.is_free),
        "free_guest_spent_cost": sum(job.counted_cost for job in spent if job.trial_session_id),
    }


async def test_rezerv_gunun_sayacinda_yer_ayirir(engine: AsyncEngine) -> None:
    await _open(engine)
    await _open(engine, is_guest=True)

    assert await _today(engine) == {"total_reserved_cost": 2_000, "free_reserved_cost": 2_000}


async def test_ucretli_mesaj_ucretsiz_sayaca_girmez(engine: AsyncEngine) -> None:
    await _give_paid_credit(engine)

    ref_id = await _open(engine)
    assert await _today(engine) == {"total_reserved_cost": 1_000}

    await _finish(engine, ref_id, cost=300)
    assert await _today(engine) == {"total_spent_cost": 300}


async def test_biten_cevabin_tahmini_yerine_gercek_tutari_sayilir(engine: AsyncEngine) -> None:
    ref_id = await _open(engine)

    await _finish(engine, ref_id, cost=300, platform_cost=50)

    assert await _today(engine) == {"total_spent_cost": 350, "free_spent_cost": 350}


async def test_misafirin_harcamasi_ayrica_sayilir(engine: AsyncEngine) -> None:
    ref_id = await _open(engine, is_guest=True)

    await _finish_guest(engine, ref_id, "failed", cost=0, platform_cost=70)

    assert await _today(engine) == {
        "total_spent_cost": 70,
        "free_spent_cost": 70,
        "free_guest_spent_cost": 70,
    }


async def test_harcamasi_ogrenilemeyen_cevap_tahminiyle_sayilir(engine: AsyncEngine) -> None:
    ref_id = await _open(engine)

    await _finish(engine, ref_id, "failed", cost=10, cost_notes=["cost_unknown"])

    assert await _today(engine) == {"total_spent_cost": 1_000, "free_spent_cost": 1_000}


async def test_ayni_istek_ve_ayni_sonuc_bir_kez_sayilir(engine: AsyncEngine) -> None:
    ref_id = await _open(engine)
    guest_id = await _open(engine, is_guest=True)

    await asyncio.gather(
        *(_open(engine, ref_id=ref_id) for _ in range(5)),
        *(_open(engine, ref_id=guest_id, is_guest=True) for _ in range(5)),
    )
    assert (await _today(engine))["total_reserved_cost"] == 2_000

    await asyncio.gather(*(_finish(engine, ref_id, cost=300) for _ in range(5)))
    assert await _today(engine) == {
        "total_spent_cost": 300,
        "total_reserved_cost": 1_000,
        "free_spent_cost": 300,
        "free_reserved_cost": 1_000,
    }


@pytest.mark.parametrize("is_guest", [False, True])
async def test_iptal_ayrilan_yeri_bir_kez_geri_verir(engine: AsyncEngine, is_guest: bool) -> None:
    ref_id = await _open(engine, is_guest=is_guest)
    await _open(engine, is_guest=is_guest)
    reservations = SqlReservations(engine)

    await asyncio.gather(*(reservations.cancel("chat", ref_id) for _ in range(5)))

    assert await _today(engine) == {"total_reserved_cost": 1_000, "free_reserved_cost": 1_000}


async def test_iptal_edilen_isin_harcamasi_yine_sayilir(engine: AsyncEngine) -> None:
    ref_id, guest_id = await _open(engine), uuid.uuid4()
    reservations = SqlReservations(engine)
    await reservations.cancel("chat", ref_id)
    # Bu iptal rezervden önce geldi, kayıtta işin sahibi yazmıyor.
    await reservations.cancel("chat", guest_id)

    await _finish(engine, ref_id, cost=300)
    await _finish_guest(engine, guest_id, cost=40)

    assert await _today(engine) == {
        "total_spent_cost": 340,
        "free_spent_cost": 340,
        "free_guest_spent_cost": 40,
    }


async def test_suresi_dolan_rezerv_frende_kalir(engine: AsyncEngine) -> None:
    ref_id = await _open(engine)
    async with engine.begin() as connection:
        await connection.execute(
            update(credit_reservations).values(status="expired", closed_at=func.now())
        )
    assert (await _today(engine))["total_reserved_cost"] == 1_000

    await _finish(engine, ref_id, cost=300)

    assert await _today(engine) == {"total_spent_cost": 300, "free_spent_cost": 300}


async def test_gece_yarisini_gecen_cevap_basladigi_gune_yazilir(engine: AsyncEngine) -> None:
    ref_id = await _open(engine)
    today = spending_day(datetime.now(UTC))
    yesterday = today - timedelta(days=1)
    async with engine.begin() as connection:
        await connection.execute(update(spendings).values(day=yesterday))
        await connection.execute(update(daily_spending).values(day=yesterday))
    await _open(engine)

    await _finish(engine, ref_id, cost=300)

    days = await _days(engine)
    assert days[yesterday] == EMPTY | {"total_spent_cost": 300, "free_spent_cost": 300}
    assert days[today] == EMPTY | {"total_reserved_cost": 1_000, "free_reserved_cost": 1_000}


async def test_sayac_eksikse_kredi_yine_kesinlesir(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    ref_id = await _open(engine)
    async with engine.begin() as connection:
        await connection.execute(delete(daily_spending))

    await _finish(engine, ref_id, cost=300)

    assert await _today(engine) == {"total_spent_cost": 300, "free_spent_cost": 300}
    assert "billing.spending_counter_drifted" in caplog.messages


async def test_karisik_istekler_ayni_anda_gelince_sayac_islerin_toplamina_esittir(
    engine: AsyncEngine,
) -> None:
    """Rezerv, iptal, olay ve onların tekrarları aynı anda, her işte başka bir sırayla."""
    chance = random.Random(320)  # noqa: S311 (tekrarlanabilir bir sıra için)

    async def job() -> None:
        ref_id, is_guest = uuid.uuid4(), chance.random() < 0.5
        finish = _finish_guest if is_guest else _finish
        steps: list[Callable[[], Awaitable[object]]] = [
            lambda: _open(engine, ref_id=ref_id, is_guest=is_guest),
            lambda: SqlReservations(engine).cancel("chat", ref_id),
            lambda: finish(engine, ref_id, cost=chance.randrange(2_000)),
            lambda: finish(engine, ref_id, "failed", cost=0, platform_cost=5),
        ]
        chosen = chance.choices(steps, weights=[4, 1, 3, 1], k=4)
        # İptalden sonra gelen rezerv reddedilir, o da olağandır.
        await asyncio.gather(steps[0](), *(step() for step in chosen), return_exceptions=True)

    await asyncio.gather(*(job() for _ in range(40)))

    [counters] = (await _days(engine)).values()
    assert counters == await _sums(engine)
    assert counters["total_spent_cost"] > 0
    assert counters["total_reserved_cost"] > 0


async def test_migration_sayaci_var_olan_islerden_doldurur(
    monkeypatch: pytest.MonkeyPatch, empty_database_url: str
) -> None:
    monkeypatch.setenv("BILLING_DATABASE_URL", empty_database_url)
    config = Config(toml_file=PYPROJECT)
    await asyncio.to_thread(command.upgrade, config, "db14667feed2")
    engine = create_engine(empty_database_url)
    first, second = date(2026, 12, 18), date(2026, 12, 19)
    member, guest = (WORKSPACE, None), (None, TRIAL)
    jobs = [
        (first, member, True, "reported", 900, 300, 400),
        (second, member, False, "open", 700, None, 700),
        (second, guest, True, "open", 80, None, 80),
        (second, guest, True, "reported", 80, 60, 60),
        (second, member, True, "cancelled", 5_000, None, 0),
    ]
    async with engine.begin() as connection:
        for day, owner, is_free, status, estimated, reported, counted in jobs:
            await connection.execute(
                insert(spendings).values(
                    source="chat",
                    ref_id=uuid.uuid4(),
                    workspace_id=owner[0],
                    trial_session_id=owner[1],
                    max_duration_seconds=300,
                    day=day,
                    is_free=is_free,
                    estimated_cost=estimated,
                    reported_cost=reported,
                    counted_cost=counted,
                    status=status,
                    expires_at=text("now()"),
                )
            )

    await asyncio.to_thread(command.upgrade, config, "head")

    days = await _days(engine)
    await engine.dispose()
    assert days == {
        first: EMPTY | {"total_spent_cost": 400, "free_spent_cost": 400},
        second: {
            "total_spent_cost": 60,
            "total_reserved_cost": 780,
            "free_spent_cost": 60,
            "free_reserved_cost": 80,
            "free_guest_spent_cost": 60,
        },
    }
