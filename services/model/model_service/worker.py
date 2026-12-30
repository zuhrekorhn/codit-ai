"""model'in arka plan süreci (model-worker): olayları RabbitMQ'ya taşır, gönderilmiş olayları
siler, soru setlerini modele sorar ve fiyatları sağlayıcıların listesiyle karşılaştırır.

API'yle aynı imajda, ayrı bir konteynerde çalışır:
    python -m model_service.worker

Durdurulunca o anki turu bitirir ve kapanır (codit_platform.worker). Relay takılırsa
(RelayStuckError) süreç hatayla kapanır, Docker onu yeniden başlatır.
"""

import asyncio

import httpx2
from codit_platform.cleanup import delete_old_rows, run_cleanup, sent_events
from codit_platform.db import create_engine
from codit_platform.outbox_gauges import run_outbox_gauges
from codit_platform.outbox_relay import EXCHANGE, run_relay
from codit_platform.worker import run_worker
from codit_platform.worker_alive import run_alive

from model_service.adapters.eval_queue import SqlEvalQueue
from model_service.adapters.eval_sets import FileEvalSets
from model_service.adapters.key_rests import RedisKeyRests
from model_service.adapters.litellm import LiteLLMGateway
from model_service.adapters.litellm_known_models import LiteLLMKnownModels
from model_service.adapters.openrouter_prices import OpenRouterPrices
from model_service.adapters.price_changes import SqlPriceChanges
from model_service.adapters.provider_key_names import SqlProviderKeyNames
from model_service.adapters.tables import model_tries, outbox
from model_service.adapters.try_events import TRIES_KEPT_FOR
from model_service.application.choose_key import KeyChooser
from model_service.application.run_evals import EvalTimes, RunEvals
from model_service.application.update_prices import UpdatePrices
from model_service.config import ModelWorkerSettings

# Worker'ın açık olduğunu gösteren kuyruk (ADR 0023).
ALIVE_QUEUE = "model-worker.alive"


async def run(
    settings: ModelWorkerSettings,
    stop: asyncio.Event,
    *,
    exchange: str = EXCHANGE,
    alive_queue: str = ALIVE_QUEUE,
    litellm_transport: httpx2.AsyncBaseTransport | None = None,
    eval_times: EvalTimes | None = None,
) -> None:
    """stop işaretlenene kadar işleri birlikte sürdürür. Relay çökerse süreç de kapanır.

    litellm_transport ve eval_times yalnızca testlerde verilir.
    """
    engine = create_engine(settings.database_url.get_secret_value())
    litellm = LiteLLMGateway(
        str(settings.litellm_url),
        settings.litellm_key.get_secret_value(),
        silence_timeout=settings.eval_silence_seconds,
        transport=litellm_transport,
    )
    known_models = LiteLLMKnownModels(
        str(settings.litellm_url),
        settings.litellm_key.get_secret_value(),
        transport=litellm_transport,
    )
    second_prices = OpenRouterPrices()
    prices = UpdatePrices(
        known_models, second_prices, SqlPriceChanges(engine), can_write=settings.price_updates
    )
    key_rests = RedisKeyRests(settings.redis_url.get_secret_value())
    evals = RunEvals(
        SqlEvalQueue(engine),
        FileEvalSets(settings.evals_dir),
        litellm,
        KeyChooser(SqlProviderKeyNames(engine), key_rests),
        times=eval_times,
    )
    try:
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(
                run_relay(
                    engine,
                    outbox,
                    producer="model",
                    url=settings.rabbitmq_url.get_secret_value(),
                    stop=stop,
                    exchange=exchange,
                )
            )
            tasks.create_task(run_outbox_gauges(engine, outbox, stop))
            tasks.create_task(
                run_alive(
                    queue=alive_queue, url=settings.rabbitmq_url.get_secret_value(), stop=stop
                )
            )
            tasks.create_task(evals.serve(stop))
            tasks.create_task(prices.serve(stop))
            # Gönderilmiş olaylar 7 gün sonra silinir (docs/DATA_RETENTION.md).
            cleanup = {
                "tbl_outbox": sent_events(engine, outbox),
                "tbl_model_tries": delete_old_rows(
                    engine, model_tries, model_tries.c.tried_at, TRIES_KEPT_FOR
                ),
            }
            tasks.create_task(run_cleanup(cleanup, stop))
    finally:
        await litellm.aclose()
        await known_models.aclose()
        await second_prices.aclose()
        await key_rests.aclose()
        await engine.dispose()


def main() -> None:
    settings = ModelWorkerSettings()
    run_worker("model-worker", settings, lambda stop: run(settings, stop))


if __name__ == "__main__":
    main()
