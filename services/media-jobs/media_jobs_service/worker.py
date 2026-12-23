"""media-jobs'un arka plan süreci (media-jobs-worker): olayları RabbitMQ'ya gönderir, hesap
silme ve sohbet olaylarını dinler, yarıda kalan işleri süpürür, silinen dosyaları ve eski kayıtları
siler.

Görseller burada değil, API sürecindeki görevlerde üretilir (ADR 0015). API'yle aynı imajda, ayrı
bir konteynerde çalışır:
    python -m media_jobs_service.worker
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import httpx2
from codit_platform.cleanup import run_cleanup
from codit_platform.consumer import Handlers, run_consumer
from codit_platform.db import create_engine
from codit_platform.http_client import ServiceClient, ServiceTokenProvider
from codit_platform.outbox_gauges import run_outbox_gauges
from codit_platform.outbox_relay import EXCHANGE, run_relay
from codit_platform.worker import run_every, run_worker

from media_jobs_service.adapters.account_events import delete_account
from media_jobs_service.adapters.billing_reservations import BillingReservations
from media_jobs_service.adapters.cleanup import cleanup_steps
from media_jobs_service.adapters.conversation_events import attach_files, purge_conversation
from media_jobs_service.adapters.job_gauges import run_job_gauges
from media_jobs_service.adapters.s3_file_store import (
    STORAGE_WORST_SECONDS,
    S3FileStore,
    storage_client,
)
from media_jobs_service.adapters.sql_file_deletions import SqlFileDeletions
from media_jobs_service.adapters.sql_stale_jobs import SqlStaleJobs
from media_jobs_service.adapters.storage_pool import StoragePool
from media_jobs_service.adapters.tables import outbox, processed_events
from media_jobs_service.application.file_cleanup import (
    FILE_CLEANUP_EVERY,
    DeleteMarkedFiles,
    DeleteUnrecordedObjects,
)
from media_jobs_service.application.orphan_check import ORPHAN_CHECK_EVERY, FindOrphanObjects
from media_jobs_service.application.sweeps import TURN_SECONDS, SweepInterrupted, SweepUnstarted
from media_jobs_service.config import MediaJobsWorkerSettings

QUEUE = "media-jobs.events"
# Havuz 5 bağlantı ve relay, süpürmeler, silme ve temizlikle paylaşılıyor. Her olay bir bağlantı
# tutar, bu yüzden aynı anda en fazla 3 olay işlenir.
PREFETCH = 3
# İşleyicisi olmayan olay ölü mektup kuyruğuna gider ve orada bekler.
HANDLERS: Handlers = {
    ("user.deleted", 1): delete_account,
    ("conversation.files_attached", 1): attach_files,
    ("conversation.purged", 1): purge_conversation,
}

SWEEP_INTERVAL_SECONDS = 60.0
# Tur kendi süresini (TURN_SECONDS) bilir ve kalanı log'a yazıp biter. Bu sınır yalnızca
# takılan bir turu keser.
SWEEP_TURN_TIMEOUT_SECONDS = TURN_SECONDS + 5
# İptal tekrarsız ve kısa sürede gider. Devre billing düzelince hemen kapansın.
CANCEL_READ_SECONDS = 2.0


async def run(
    settings: MediaJobsWorkerSettings,
    stop: asyncio.Event,
    *,
    exchange: str = EXCHANGE,
    queue: str = QUEUE,
    transport: httpx2.AsyncBaseTransport | None = None,
    sweep_interval: float = SWEEP_INTERVAL_SECONDS,
    file_cleanup_interval: float = FILE_CLEANUP_EVERY.total_seconds(),
) -> None:
    """stop işaretlenene kadar işleri birlikte sürdürür. Relay çökerse süreç de kapanır.

    transport yalnızca testlerde verilir, Keycloak ile billing'in yerine geçer.
    """
    engine = create_engine(
        settings.database_url.get_secret_value(), max_connections=settings.db_max_connections
    )
    keycloak = ServiceClient("keycloak", str(settings.keycloak_url), transport=transport)
    token = ServiceTokenProvider(
        keycloak,
        client_id="media-jobs",
        client_secret=settings.keycloak_client_secret.get_secret_value(),
    )
    billing = ServiceClient(
        "billing",
        str(settings.billing_url),
        auth=token,
        transport=transport,
        read_timeout=CANCEL_READ_SECONDS,
        reset_timeout=1.0,
    )
    pool = StoragePool()
    client = storage_client(
        endpoint=settings.storage_endpoint,
        region=settings.storage_region,
        addressing_style=settings.storage_addressing_style,
        access_key=settings.storage_access_key.get_secret_value(),
        secret_key=settings.storage_secret_key.get_secret_value(),
    )
    files = S3FileStore(client, settings.storage_bucket, pool)
    stale = SqlStaleJobs(engine)
    sweeps: dict[str, Callable[[], Awaitable[bool]]] = {
        "sweep_unstarted": SweepUnstarted(stale, BillingReservations(billing, cancelling=billing)),
        "sweep_interrupted": SweepInterrupted(stale, files, call_seconds=STORAGE_WORST_SECONDS),
    }
    rows = SqlFileDeletions(engine)
    deletions: dict[str, Callable[[], Awaitable[bool]]] = {
        "file_cleanup": DeleteMarkedFiles(rows, files, call_seconds=STORAGE_WORST_SECONDS),
        "unrecorded_objects": DeleteUnrecordedObjects(
            rows, files, files, call_seconds=STORAGE_WORST_SECONDS
        ),
    }
    orphans = FindOrphanObjects(
        rows,
        files,
        files,
        delete=settings.delete_orphans,
        now=lambda: datetime.now(UTC),
        call_seconds=STORAGE_WORST_SECONDS,
    )
    try:
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(
                run_relay(
                    engine,
                    outbox,
                    producer="media-jobs",
                    url=settings.rabbitmq_url.get_secret_value(),
                    stop=stop,
                    exchange=exchange,
                )
            )
            tasks.create_task(
                run_consumer(
                    engine,
                    processed_events,
                    queue=queue,
                    url=settings.rabbitmq_url.get_secret_value(),
                    handlers=HANDLERS,
                    stop=stop,
                    prefetch=PREFETCH,
                )
            )
            # İki ayrı döngü: billing yavaşlarsa yarıda kalan görsellerin süpürmesi aksamaz.
            for name, sweep in sweeps.items():
                tasks.create_task(
                    run_every(
                        sweep_interval,
                        sweep,
                        stop,
                        name=name,
                        turn_timeout=SWEEP_TURN_TIMEOUT_SECONDS,
                    )
                )
            # Silinen dosyaların nesnesi ve satırı, silinen hesapların kaydı olmayan nesneleri.
            # Depo yavaşlarsa süpürmeler aksamaz.
            for name, deletion in deletions.items():
                tasks.create_task(
                    run_every(
                        file_cleanup_interval,
                        deletion,
                        stop,
                        name=name,
                        turn_timeout=SWEEP_TURN_TIMEOUT_SECONDS,
                    )
                )
            tasks.create_task(
                run_every(
                    ORPHAN_CHECK_EVERY.total_seconds(),
                    orphans,
                    stop,
                    name="orphan_check",
                    turn_timeout=SWEEP_TURN_TIMEOUT_SECONDS,
                )
            )
            tasks.create_task(run_outbox_gauges(engine, outbox, stop))
            tasks.create_task(run_job_gauges(engine, stop))
            tasks.create_task(run_cleanup(cleanup_steps(engine), stop))
    finally:
        pool.close()
        client.close()
        await billing.aclose()
        await keycloak.aclose()
        await engine.dispose()


def main() -> None:
    settings = MediaJobsWorkerSettings()
    run_worker("media-jobs-worker", settings, lambda stop: run(settings, stop))


if __name__ == "__main__":
    main()
