"""Son günlerin harcama toplamları, usage'ın aynı günler için ölçtüğüyle karşılaştırılsın diye.

İki servis birbirini çağırmaz. Fark Grafana'daki panoda hesaplanır (infra/README.md).
"""

from collections.abc import Mapping
from datetime import date, datetime, timedelta

from codit_platform.gauges import LatestGauge
from sqlalchemy import Date, and_, cast, func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.tables import credit_reservations, spendings
from billing_service.domain.credits import MILLICREDIT_COST
from billing_service.domain.daily_spending import SPENDING_TIMEZONE, spending_day

INTERVAL_SECONDS = 60 * 60.0
TURN_SECONDS = 60.0
# Dün ve öncesi. Bugün hâlâ değişiyor. Daha eski günlerin kayıtları silinmeye başlıyor, çünkü
# kayıt açıldıktan 7 gün sonra silinir, gün ise cevabın bittiği gündür.
FULL_DAYS = 5

_costs = LatestGauge(
    "codit.billing.daily_cost",
    unit="{microcent}",
    description="Günün harcaması. credit: krediye yansıyan, uncovered: kredinin yetmediği kısım.",
    max_age=2 * INTERVAL_SECONDS + TURN_SECONDS,
)
_jobs = LatestGauge(
    "codit.billing.daily_jobs",
    unit="{job}",
    description="O gün sonucu gelen iş sayısı. settled: kredisi kesinleşen.",
    max_age=2 * INTERVAL_SECONDS + TURN_SECONDS,
)


async def measure_daily_costs(
    engine: AsyncEngine, *, costs: LatestGauge = _costs, jobs: LatestGauge = _jobs
) -> None:
    for day, totals in (await _read(engine)).items():
        label = {"day": day.isoformat()}
        for kind in ("reported", "credit", "uncovered"):
            costs.set(totals[kind], label | {"kind": kind})
        jobs.set(totals["jobs"], label | {"kind": "all"})
        jobs.set(totals["settled"], label | {"kind": "settled"})


async def _read(engine: AsyncEngine) -> Mapping[date, dict[str, int]]:
    job, reservation = spendings.c, credit_reservations.c
    # Sütun eklenmeden önce biten işte olayın zamanı yazmaz.
    finished_at = func.coalesce(job.occurred_at, job.created_at)
    day = cast(func.timezone(SPENDING_TIMEZONE.key, finished_at), Date)
    # Düşen kredi yukarı yuvarlanır. Bu yüzden credit, gerçek tutardan iş başına 1 milikrediden
    # az büyük olabilir.
    millicredits = reservation.actual_millicredits + reservation.uncovered_millicredits
    async with engine.connect() as connection:
        now: datetime = (await connection.execute(select(func.now()))).scalar_one()
        today = spending_day(now)
        totals = await connection.execute(
            select(
                day.label("day"),
                func.sum(job.reported_cost).label("reported"),
                func.coalesce(func.sum(millicredits) * MILLICREDIT_COST, 0).label("credit"),
                func.coalesce(
                    func.sum(reservation.uncovered_millicredits) * MILLICREDIT_COST, 0
                ).label("uncovered"),
                func.count().label("jobs"),
                func.count(reservation.id).label("settled"),
            )
            .outerjoin(
                credit_reservations,
                and_(
                    reservation.source == job.source,
                    reservation.ref_id == job.ref_id,
                    reservation.status == "settled",
                ),
            )
            # model'in kendi istekleri usage'da yönetici satırındadır, o da bu toplama girmez.
            .where(job.source != "model")
            .where(job.status == "reported", day >= today - timedelta(days=FULL_DAYS), day < today)
            .group_by(day)
        )
        found = {row.day: {name: int(row._mapping[name]) for name in _EMPTY} for row in totals}
    # İşi olmayan gün de 0 olarak gönderilir, yoksa panoda karşılaştırılacak bir şey kalmazdı.
    days = (today - timedelta(days=back) for back in range(1, FULL_DAYS + 1))
    return {one: found.get(one, _EMPTY) for one in days}


_EMPTY = {"reported": 0, "credit": 0, "uncovered": 0, "jobs": 0, "settled": 0}
