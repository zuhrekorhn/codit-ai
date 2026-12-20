"""Son günlerin harcama toplamları, billing'in aynı günler için ölçtüğüyle karşılaştırılsın diye.

İki servis birbirini çağırmaz. Fark Grafana'daki panoda hesaplanır (infra/README.md).
"""

from collections.abc import Mapping
from datetime import date, datetime, timedelta

from codit_platform.gauges import LatestGauge
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.tables import usage_daily
from usage_service.domain.usage_record import ADMIN_WORKSPACE_ID, USAGE_TIMEZONE

INTERVAL_SECONDS = 60 * 60.0
TURN_SECONDS = 60.0
# Dün ve öncesi. billing de aynı beş günü ölçer (billing_service/adapters/daily_costs.py).
FULL_DAYS = 5

_costs = LatestGauge(
    "codit.usage.daily_cost",
    unit="{microcent}",
    description="Günün harcaması. platform: total'ın kullanıcıya yansımayan kısmı.",
    max_age=2 * INTERVAL_SECONDS + TURN_SECONDS,
)
_jobs = LatestGauge(
    "codit.usage.daily_jobs",
    unit="{job}",
    description="O gün biten iş sayısı. cost_unknown: tutarı tam öğrenilemeyen.",
    max_age=2 * INTERVAL_SECONDS + TURN_SECONDS,
)


async def measure_daily_costs(
    engine: AsyncEngine, *, costs: LatestGauge = _costs, jobs: LatestGauge = _jobs
) -> None:
    for day, (total, platform, count, unknown) in (await _read(engine)).items():
        label = {"day": day.isoformat()}
        costs.set(total, label | {"kind": "total"})
        costs.set(platform, label | {"kind": "platform"})
        jobs.set(count, label | {"kind": "all"})
        jobs.set(unknown, label | {"kind": "cost_unknown"})


async def _read(engine: AsyncEngine) -> Mapping[date, tuple[int, ...]]:
    column = usage_daily.c
    async with engine.connect() as connection:
        now: datetime = (await connection.execute(select(func.now()))).scalar_one()
        today = now.astimezone(USAGE_TIMEZONE).date()
        rows = await connection.execute(
            select(
                column.usage_date,
                func.sum(column.total_cost),
                func.sum(column.platform_cost),
                func.sum(column.request_count),
                func.sum(column.unknown_cost_count),
            )
            .where(
                column.usage_date >= today - timedelta(days=FULL_DAYS),
                column.usage_date < today,
                # Yöneticinin denemesi billing'e hiç uğramaz. Misafirin satırında alan boştur,
                # düz bir karşılaştırma onu da elerdi.
                column.workspace_id.is_distinct_from(ADMIN_WORKSPACE_ID),
            )
            .group_by(column.usage_date)
        )
        # SUM numeric döner.
        found = {day: tuple(int(total) for total in totals) for day, *totals in rows}
    # İşi olmayan gün de 0 olarak gönderilir, yoksa panoda karşılaştırılacak bir şey kalmazdı.
    days = (today - timedelta(days=back) for back in range(1, FULL_DAYS + 1))
    return {day: found.get(day, (0, 0, 0, 0)) for day in days}
