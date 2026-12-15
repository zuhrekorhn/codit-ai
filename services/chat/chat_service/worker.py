"""chat'in arka plan süreci (chat-worker): outbox relay, olay dinleyicisi, yarıda kalan
cevapların bekçisi ve temizlik görevi.

API'yle aynı imajda, ayrı bir konteynerde çalışır:
    python -m chat_service.worker

Durdurulunca o anki turu bitirir ve kapanır (codit_platform.worker). Relay takılırsa
(RelayStuckError) süreç hatayla kapanır, Docker onu yeniden başlatır.
"""

import asyncio

from codit_platform.cleanup import run_cleanup
from codit_platform.consumer import Event, Handlers, run_consumer
from codit_platform.db import create_engine
from codit_platform.outbox_relay import EXCHANGE, run_relay
from codit_platform.worker import run_every, run_worker
from sqlalchemy.ext.asyncio import AsyncSession

from chat_service.adapters.account_events import to_claim, to_deleted_account
from chat_service.adapters.answers import SqlOpenAnswers
from chat_service.adapters.cleanup import cleanup_steps
from chat_service.adapters.conversation_claims import claim_conversations
from chat_service.adapters.deleted_accounts import SqlDeletedAccounts
from chat_service.adapters.tables import outbox, processed_events
from chat_service.application.close_stale_answers import CloseStaleAnswers
from chat_service.application.delete_account import DeleteAccount
from chat_service.config import ChatWorkerSettings

SERVICE = "chat-worker"
QUEUE = "chat.events"
WATCHDOG_INTERVAL_SECONDS = 60.0
# Cevap vermeyen bir veritabanı bekçiyi sonsuza kadar bekletmesin.
WATCHDOG_TURN_SECONDS = 30.0


async def _claim_conversations(session: AsyncSession, event: Event) -> None:
    """Yeni üyenin misafirken yazdığı sohbeti hesabına geçirir.

    Bunu normalde arayüz üyelik biter bitmez ister. Olay, sayfa o arada kapanırsa diyedir.
    """
    claim = to_claim(event)
    if claim is not None:
        await claim_conversations(session, *claim)


async def _delete_account(session: AsyncSession, event: Event) -> None:
    await DeleteAccount(SqlDeletedAccounts(session))(to_deleted_account(event))


# Medya olaylarını henüz kimse yayınlamıyor.
HANDLERS: Handlers = {
    ("user.registered", 1): _claim_conversations,
    ("user.deleted", 1): _delete_account,
}


async def run(
    settings: ChatWorkerSettings,
    stop: asyncio.Event,
    *,
    exchange: str = EXCHANGE,
    queue: str = QUEUE,
) -> None:
    """stop işaretlenene kadar dört işi birlikte sürdürür. Relay ya da dinleyici çökerse
    süreç de kapanır."""
    engine = create_engine(settings.database_url.get_secret_value())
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
                    CloseStaleAnswers(SqlOpenAnswers(engine)),
                    stop,
                    name="watchdog",
                    turn_timeout=WATCHDOG_TURN_SECONDS,
                )
            )
            tasks.create_task(run_cleanup(cleanup_steps(engine), stop))
    finally:
        await engine.dispose()


def main() -> None:
    settings = ChatWorkerSettings()
    run_worker(SERVICE, settings, lambda stop: run(settings, stop))


if __name__ == "__main__":
    main()
