"""Günlük harcama toplamları: gerçek olaylar ve gerçek PostgreSQL ile."""

from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest
from codit_platform.gauges import LatestGauge
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.daily_costs import measure_daily_costs
from usage_service.domain.usage_record import USAGE_TIMEZONE

pytestmark = pytest.mark.anyio


class _Sent(LatestGauge):
    """Gönderilecek değerleri gün ve türe göre tutar."""

    def __init__(self) -> None:
        self.values: dict[tuple[str, str], float] = {}

    def set(self, value: float, labels: Any = None) -> None:
        self.values[labels["day"], labels["kind"]] = value


def _day(back: int) -> date:
    return datetime.now(UTC).astimezone(USAGE_TIMEZONE).date() - timedelta(days=back)


def _at(back: int, hour: int, minute: int = 0) -> str:
    return datetime.combine(_day(back), time(hour, minute), USAGE_TIMEZONE).isoformat()


async def test_gunun_toplamlari_yonetici_denemesi_olmadan(
    engine: AsyncEngine, send: Callable[..., Any]
) -> None:
    member, guest = "message.completed.v1/valid-member-auto", "message.completed.v1/valid-trial"
    known: dict[str, Any] = {"platform_cost": 0, "cost_notes": []}
    await send(member, _at(2, 0, 1), cost=250, platform_cost=50, cost_notes=[])
    # Misafirin bütün tutarı platform gideridir. Alanı boş olduğu için elenmemeli.
    await send(guest, _at(2, 23, 59), cost=70, platform_cost=0, cost_notes=["cost_unknown"])
    await send("model.tried.v1/valid-answered", _at(2, 12), cost=5_000)
    await send(member, _at(1, 0, 1), cost=100, **known)
    # Altı gün öncesi ve bugün pencerenin dışındadır.
    await send(member, _at(6, 23, 59), cost=999, **known)
    await send(member, datetime.now(UTC).isoformat(), cost=999, **known)

    costs, jobs = _Sent(), _Sent()
    await measure_daily_costs(engine, costs=costs, jobs=jobs)

    empty = {(_day(back).isoformat(), kind): 0 for back in range(1, 6) for kind in ("total", "all")}
    two, one = _day(2).isoformat(), _day(1).isoformat()
    assert {key: value for key, value in costs.values.items() if key[1] == "total"} == {
        key: 0 for key in empty if key[1] == "total"
    } | {(two, "total"): 370, (one, "total"): 100}
    assert (costs.values[two, "platform"], costs.values[one, "platform"]) == (120, 0)
    assert {key: value for key, value in jobs.values.items() if key[1] == "all"} == {
        key: 0 for key in empty if key[1] == "all"
    } | {(two, "all"): 2, (one, "all"): 1}
    assert (jobs.values[two, "cost_unknown"], jobs.values[one, "cost_unknown"]) == (1, 0)
