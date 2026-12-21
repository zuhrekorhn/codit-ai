"""Görsel işlerinin ölçümleri: kaç iş açık, en eskisi ne kadar bekliyor, son bir saatte nasıl
kapandılar. Worker 30 saniyede bir veritabanından okur (codit_platform/outbox_gauges.py'nin kalıbı).

Etiketler sabit kümelerden gelir. İş, kullanıcı ya da çalışma alanı kimliği konmaz.
"""

import asyncio
from datetime import timedelta
from typing import Any, get_args

from codit_platform.gauges import LatestGauge
from codit_platform.worker import run_every
from sqlalchemy import ColumnElement, Select, case, func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.tables import media_jobs
from media_jobs_service.domain.job import ErrorCode

INTERVAL_SECONDS = 30.0
TURN_SECONDS = 10.0
# Üst üste iki okuma kaçarsa eski sayı gönderilmez.
_MAX_AGE = 3 * INTERVAL_SECONDS
FINISHED_WITHIN = timedelta(hours=1)
# Her turda hepsi yazılır, işi olmayan 0. Yazılmayan seri panoda "veri yok" olurdu.
OUTCOMES = ("completed", *get_args(ErrorCode))

_open_jobs = LatestGauge(
    "codit.media.open_jobs",
    unit="{job}",
    description="Açık iş sayısı. waiting: rezervini bekleyen ya da başlatılmayı bekleyen.",
    max_age=_MAX_AGE,
)
_oldest_age = LatestGauge(
    "codit.media.oldest_open_age",
    unit="s",
    description="En eski açık işin yaşı. waiting açılıştan, running başlangıçtan sayılır.",
    max_age=_MAX_AGE,
)
_finished_jobs = LatestGauge(
    "codit.media.finished_jobs",
    unit="{job}",
    description="Son bir saatte kapanan işler: completed ya da hata kodu.",
    max_age=_MAX_AGE,
)


def _open(condition: ColumnElement[bool], since: ColumnElement[Any]) -> Select[int, Any]:
    # Koşul kısmi indeksinkiyle birebir aynı, yoksa sayım bütün tabloyu tarar (tables.py).
    age = func.coalesce(func.extract("epoch", func.now() - func.min(since)), 0)
    return select(func.count(), age).where(condition)


async def read_jobs(
    engine: AsyncEngine,
    *,
    open_jobs: LatestGauge = _open_jobs,
    oldest_age: LatestGauge = _oldest_age,
    finished_jobs: LatestGauge = _finished_jobs,
) -> None:
    jobs = media_jobs.c
    queries = {
        "waiting": _open(jobs.status.in_(("reserving", "reserved")), jobs.created_at),
        "running": _open(jobs.status == "running", jobs.started_at),
    }
    outcome = case((jobs.status == "completed", "completed"), else_=jobs.error_code)
    finished = (
        select(outcome, func.count())
        .where(jobs.finished_at > func.now() - FINISHED_WITHIN)
        .group_by(outcome)
    )
    async with engine.connect() as connection:
        states = {state: (await connection.execute(q)).one() for state, q in queries.items()}
        rows = (await connection.execute(finished)).all()
    counts = {row[0]: row[1] for row in rows}
    for state, (count, seconds) in states.items():
        open_jobs.set(count, {"state": state})
        oldest_age.set(float(seconds), {"state": state})
    for name in OUTCOMES:
        finished_jobs.set(counts.get(name, 0), {"outcome": name})


async def run_job_gauges(engine: AsyncEngine, stop: asyncio.Event) -> None:
    """stop işaretlenene kadar işleri ölçer. media-jobs-worker çalıştırır."""
    await run_every(
        INTERVAL_SECONDS,
        lambda: read_jobs(engine),
        stop,
        name="media_gauges",
        turn_timeout=TURN_SECONDS,
    )
