"""account'un arka plan süreci (account-worker): olayları RabbitMQ'ya taşır, silinen hesabın
girişini kapatır, üye engellerini Keycloak'a işler, doğrulanmayan ve kabul edilmeyen üyelik
denemelerini, saklama süresi dolan kayıtları siler.

API'yle aynı imajda, ayrı bir konteynerde çalışır:
    python -m account_service.worker

Durdurulunca o anki turu bitirir ve kapanır (codit_platform.worker). Relay takılırsa
(RelayStuckError) süreç hatayla kapanır, Docker onu yeniden başlatır.
"""

import asyncio

from codit_platform.cleanup import INTERVAL_SECONDS, run_cleanup
from codit_platform.db import create_engine
from codit_platform.outbox_gauges import run_outbox_gauges
from codit_platform.outbox_relay import EXCHANGE, run_relay
from codit_platform.worker import run_every, run_worker
from codit_platform.worker_alive import run_alive

from account_service.adapters.blocks import SqlUserBlocks
from account_service.adapters.cleanup import cleanup_steps
from account_service.adapters.deletions import SqlAccountDeletions
from account_service.adapters.keycloak import open_identity_provider
from account_service.adapters.profiles import SqlProfileRepository
from account_service.adapters.rejected_signups import SqlRejectedSignups
from account_service.adapters.signup_settings import SqlSignupSettings
from account_service.adapters.tables import outbox
from account_service.application.block_user import ApplyBlocks
from account_service.application.delete_account import CloseIdentities, EraseIdentities
from account_service.application.erase_signups import EraseRejectedSignups, EraseUnverifiedSignups
from account_service.config import AccountWorkerSettings

# Worker'ın açık olduğunu gösteren kuyruk (ADR 0023).
ALIVE_QUEUE = "account-worker.alive"
# Girişi API, silme anında kapatır. Worker yalnızca o sırada kapatılamayanları dener.
CLOSE_INTERVAL_SECONDS = 60.0
CLOSE_TURN_SECONDS = 120.0
ERASE_TURN_SECONDS = 600.0


async def run(
    settings: AccountWorkerSettings,
    stop: asyncio.Event,
    *,
    exchange: str = EXCHANGE,
    alive_queue: str = ALIVE_QUEUE,
) -> None:
    """stop işaretlenene kadar işleri birlikte sürdürür. Relay çökerse süreç de kapanır."""
    engine = create_engine(settings.database_url.get_secret_value())
    keycloak = open_identity_provider(
        str(settings.keycloak_url), settings.keycloak_client_secret.get_secret_value()
    )
    try:
        async with keycloak as identities, asyncio.TaskGroup() as tasks:
            deletions = SqlAccountDeletions(engine)
            profiles = SqlProfileRepository(engine)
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
                    CloseIdentities(deletions, identities),
                    stop,
                    name="close_identities",
                    turn_timeout=CLOSE_TURN_SECONDS,
                )
            )
            tasks.create_task(
                run_every(
                    INTERVAL_SECONDS,
                    EraseIdentities(deletions, identities),
                    stop,
                    name="erase_identities",
                    turn_timeout=ERASE_TURN_SECONDS,
                )
            )
            tasks.create_task(
                run_every(
                    CLOSE_INTERVAL_SECONDS,
                    ApplyBlocks(SqlUserBlocks(engine), identities),
                    stop,
                    name="apply_blocks",
                    turn_timeout=CLOSE_TURN_SECONDS,
                )
            )
            tasks.create_task(
                run_every(
                    INTERVAL_SECONDS,
                    EraseUnverifiedSignups(profiles, identities),
                    stop,
                    name="erase_unverified_signups",
                    turn_timeout=ERASE_TURN_SECONDS,
                )
            )
            tasks.create_task(
                run_every(
                    INTERVAL_SECONDS,
                    EraseRejectedSignups(
                        SqlRejectedSignups(engine), SqlSignupSettings(engine), profiles, identities
                    ),
                    stop,
                    name="erase_rejected_signups",
                    turn_timeout=ERASE_TURN_SECONDS,
                )
            )
            tasks.create_task(run_outbox_gauges(engine, outbox, stop))
            tasks.create_task(
                run_alive(
                    queue=alive_queue, url=settings.rabbitmq_url.get_secret_value(), stop=stop
                )
            )
            tasks.create_task(run_cleanup(cleanup_steps(engine), stop))
    finally:
        await engine.dispose()


def main() -> None:
    settings = AccountWorkerSettings()
    run_worker("account-worker", settings, lambda stop: run(settings, stop))


if __name__ == "__main__":
    main()
