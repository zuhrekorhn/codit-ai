"""account'un arka plan süreci (account-worker): olayları RabbitMQ'ya taşır, silinen hesabın
girişini kapatır ve gönderilmiş olayları siler.

API'yle aynı imajda, ayrı bir konteynerde çalışır:
    python -m account_service.worker

Durdurulunca o anki turu bitirir ve kapanır (codit_platform.worker). Relay takılırsa
(RelayStuckError) süreç hatayla kapanır, Docker onu yeniden başlatır.
"""

import asyncio

from codit_platform.cleanup import run_cleanup, sent_events
from codit_platform.db import create_engine
from codit_platform.outbox_relay import EXCHANGE, run_relay
from codit_platform.worker import run_every, run_worker

from account_service.adapters.deletions import SqlAccountDeletions
from account_service.adapters.keycloak import open_identity_provider
from account_service.adapters.tables import outbox
from account_service.application.delete_account import CloseIdentities
from account_service.config import AccountWorkerSettings

# Girişi API, silme anında kapatır. Worker yalnızca o sırada kapatılamayanları dener.
CLOSE_INTERVAL_SECONDS = 60.0
CLOSE_TURN_SECONDS = 120.0


async def run(
    settings: AccountWorkerSettings, stop: asyncio.Event, *, exchange: str = EXCHANGE
) -> None:
    """stop işaretlenene kadar üç işi birlikte sürdürür. Relay çökerse süreç de kapanır."""
    engine = create_engine(settings.database_url.get_secret_value())
    keycloak = open_identity_provider(
        str(settings.keycloak_url), settings.keycloak_client_secret.get_secret_value()
    )
    try:
        async with keycloak as identities, asyncio.TaskGroup() as tasks:
            tasks.create_task(
                run_relay(
                    engine,
                    outbox,
                    producer="account",
                    url=settings.rabbitmq_url.get_secret_value(),
                    stop=stop,
                    exchange=exchange,
                )
            )
            tasks.create_task(
                run_every(
                    CLOSE_INTERVAL_SECONDS,
                    CloseIdentities(SqlAccountDeletions(engine), identities),
                    stop,
                    name="close_identities",
                    turn_timeout=CLOSE_TURN_SECONDS,
                )
            )
            tasks.create_task(run_cleanup({"tbl_outbox": sent_events(engine, outbox)}, stop))
    finally:
        await engine.dispose()


def main() -> None:
    settings = AccountWorkerSettings()
    run_worker("account-worker", settings, lambda stop: run(settings, stop))


if __name__ == "__main__":
    main()
