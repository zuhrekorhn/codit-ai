"""chat'in arka plan süreci (chat-worker): outbox relay, olay dinleyicisi, yarıda kalan
cevapların bekçisi, olayı gelmeyen görsellerin bekçisi, harcamayı sonradan öğrenen görev ve
temizlik görevi.

API'yle aynı imajda, ayrı bir konteynerde çalışır:
    python -m chat_service.worker

Durdurulunca o anki turu bitirir ve kapanır (codit_platform.worker). Relay takılırsa
(RelayStuckError) süreç hatayla kapanır, Docker onu yeniden başlatır.
"""

import asyncio
from datetime import UTC, datetime

import httpx2
from codit_platform.cleanup import run_cleanup
from codit_platform.consumer import Event, Handlers, run_consumer
from codit_platform.db import create_engine
from codit_platform.http_client import ServiceClient, ServiceTokenProvider
from codit_platform.outbox_gauges import run_outbox_gauges
from codit_platform.outbox_relay import EXCHANGE, run_relay
from codit_platform.worker import run_every, run_worker
from sqlalchemy.ext.asyncio import AsyncSession

from chat_service.adapters.account_events import to_claim, to_deleted_account
from chat_service.adapters.answers import SqlOpenAnswers
from chat_service.adapters.cleanup import cleanup_steps
from chat_service.adapters.conversation_claims import claim_conversations
from chat_service.adapters.deleted_accounts import SqlDeletedAccounts
from chat_service.adapters.late_spendings import SqlLateSpendings
from chat_service.adapters.media_events import link_media
from chat_service.adapters.media_jobs_conversations import HttpMediaConversations
from chat_service.adapters.media_jobs_jobs import HttpMediaJobs
from chat_service.adapters.model_service import HttpModelService
from chat_service.adapters.purged_conversations import SqlConversationRecords
from chat_service.adapters.tables import outbox, processed_events
from chat_service.adapters.waiting_images import SqlWaitingImages
from chat_service.application.close_stale_answers import CloseStaleAnswers
from chat_service.application.close_waiting_images import CloseWaitingImages
from chat_service.application.delete_account import DeleteAccount
from chat_service.application.learn_late_spendings import LearnLateSpendings
from chat_service.application.reconcile_media import (
    RECONCILE_EVERY,
    ReconcileMediaConversations,
)
from chat_service.config import ChatWorkerSettings

SERVICE = "chat-worker"
QUEUE = "chat.events"
WATCHDOG_INTERVAL_SECONDS = 60.0
# Cevap vermeyen bir veritabanı bekçiyi sonsuza kadar bekletmesin.
WATCHDOG_TURN_SECONDS = 30.0
IMAGE_WATCHDOG_INTERVAL_SECONDS = 60.0
# Bir turda en çok 100 görsel sorulur. media-jobs cevap vermezse tur ilk hatada biter.
IMAGE_WATCHDOG_TURN_SECONDS = 50.0
LATE_SPENDING_INTERVAL_SECONDS = 60.0
LATE_SPENDING_TURN_SECONDS = 30.0
# Günlük karşılaştırma birkaç sayfa okur. Sayfa başına istemcinin tekrarları da sığar.
RECONCILE_TURN_SECONDS = 60.0
# İlk karşılaştırma açılıştan sonra başlar. Servisler birlikte açılırken media-jobs henüz hazır
# olmayabilir.
RECONCILE_FIRST_AFTER_SECONDS = 600.0


async def _claim_conversations(session: AsyncSession, event: Event) -> None:
    """Yeni üyenin misafirken yazdığı sohbeti hesabına geçirir.

    Bunu normalde arayüz üyelik biter bitmez ister. Olay, sayfa o arada kapanırsa diyedir.
    """
    claim = to_claim(event)
    if claim is not None:
        await claim_conversations(session, *claim)


async def _delete_account(session: AsyncSession, event: Event) -> None:
    await DeleteAccount(SqlDeletedAccounts(session))(to_deleted_account(event))


HANDLERS: Handlers = {
    ("user.registered", 1): _claim_conversations,
    ("user.deleted", 1): _delete_account,
    ("media.completed", 1): link_media,
    ("media.failed", 1): link_media,
}


async def run(
    settings: ChatWorkerSettings,
    stop: asyncio.Event,
    *,
    exchange: str = EXCHANGE,
    queue: str = QUEUE,
    transport: httpx2.AsyncBaseTransport | None = None,
) -> None:
    """stop işaretlenene kadar yedi işi birlikte sürdürür. Relay ya da dinleyici çökerse
    süreç de kapanır.

    transport yalnızca testlerde verilir, Keycloak, model ve media-jobs'un yerine geçer.
    """
    engine = create_engine(settings.database_url.get_secret_value())
    keycloak = ServiceClient("keycloak", str(settings.keycloak_url), transport=transport)
    token = ServiceTokenProvider(
        keycloak,
        client_id="chat",
        client_secret=settings.keycloak_client_secret.get_secret_value(),
    )
    # Süreler bekçinin 2 saniyesinden kısadır. Yoksa hata devreye sayılmaz ve model kapalıyken
    # her cevap için yeniden beklenirdi.
    model = ServiceClient(
        "model",
        str(settings.model_url),
        auth=token,
        transport=transport,
        connect_timeout=1.0,
        read_timeout=1.5,
    )
    spendings = HttpModelService(model, spending=model)
    media_jobs = ServiceClient(
        "media-jobs", str(settings.media_jobs_url), auth=token, transport=transport
    )
    reconcile = ReconcileMediaConversations(
        HttpMediaConversations(media_jobs),
        SqlConversationRecords(engine),
        republish=settings.republish_purged,
        now=lambda: datetime.now(UTC),
    )
    try:
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(
                run_relay(
                    engine,
                    outbox,
                    producer="chat",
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
                )
            )
            tasks.create_task(
                run_every(
                    WATCHDOG_INTERVAL_SECONDS,
                    CloseStaleAnswers(SqlOpenAnswers(engine), spendings),
                    stop,
                    name="watchdog",
                    turn_timeout=WATCHDOG_TURN_SECONDS,
                )
            )
            tasks.create_task(
                run_every(
                    IMAGE_WATCHDOG_INTERVAL_SECONDS,
                    CloseWaitingImages(
                        SqlWaitingImages(engine),
                        HttpMediaJobs(media_jobs),
                        now=lambda: datetime.now(UTC),
                    ),
                    stop,
                    name="image_watchdog",
                    turn_timeout=IMAGE_WATCHDOG_TURN_SECONDS,
                )
            )
            tasks.create_task(
                run_every(
                    LATE_SPENDING_INTERVAL_SECONDS,
                    LearnLateSpendings(SqlLateSpendings(engine), spendings),
                    stop,
                    name="late_spendings",
                    turn_timeout=LATE_SPENDING_TURN_SECONDS,
                )
            )
            tasks.create_task(
                run_every(
                    RECONCILE_EVERY.total_seconds(),
                    reconcile,
                    stop,
                    name="media_reconcile",
                    turn_timeout=RECONCILE_TURN_SECONDS,
                    first_after=RECONCILE_FIRST_AFTER_SECONDS,
                )
            )
            tasks.create_task(run_outbox_gauges(engine, outbox, stop))
            tasks.create_task(run_cleanup(cleanup_steps(engine), stop))
    finally:
        await media_jobs.aclose()
        await model.aclose()
        await keycloak.aclose()
        await engine.dispose()


def main() -> None:
    # Değerler ortam değişkenlerinden gelir, editör bunu göremez.
    settings = ChatWorkerSettings()  # pyright: ignore[reportCallIssue]
    run_worker(SERVICE, settings, lambda stop: run(settings, stop))


if __name__ == "__main__":
    main()
