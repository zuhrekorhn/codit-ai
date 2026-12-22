"""model'in arka plan süreci (model-worker): olayları RabbitMQ'ya taşır, gönderilmiş olayları
siler ve soru setlerini modele sorar.

API'yle aynı imajda, ayrı bir konteynerde çalışır:
    python -m model_service.worker

Durdurulunca o anki turu bitirir ve kapanır (codit_platform.worker). Relay takılırsa
(RelayStuckError) süreç hatayla kapanır, Docker onu yeniden başlatır.
"""

import asyncio

import httpx2
from codit_platform.cleanup import run_cleanup, sent_events
from codit_platform.db import create_engine
from codit_platform.outbox_gauges import run_outbox_gauges
from codit_platform.outbox_relay import EXCHANGE, run_relay
from codit_platform.worker import run_worker

from model_service.adapters.eval_queue import SqlEvalQueue
from model_service.adapters.eval_sets import FileEvalSets
from model_service.adapters.litellm import LiteLLMGateway
from model_service.adapters.tables import outbox
from model_service.application.run_evals import EvalTimes, RunEvals
from model_service.config import ModelWorkerSettings


async def run(
    settings: ModelWorkerSettings,
    stop: asyncio.Event,
    *,
    exchange: str = EXCHANGE,
    litellm_transport: httpx2.AsyncBaseTransport | None = None,
    eval_times: EvalTimes | None = None,
) -> None:
    """stop işaretlenene kadar işleri birlikte sürdürür. Relay çökerse süreç de kapanır.

    litellm_transport ve eval_times yalnızca testlerde verilir.
    """
    engine = create_engine(settings.database_url.get_secret_value())
    litellm = LiteLLMGateway(
        str(settings.litellm_url),
        settings.litellm_master_key.get_secret_value(),
        silence_timeout=settings.eval_silence_seconds,
        transport=litellm_transport,
    )
    evals = RunEvals(
        SqlEvalQueue(engine), FileEvalSets(settings.evals_dir), litellm, times=eval_times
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
            tasks.create_task(evals.serve(stop))
            # Gönderilmiş olaylar 7 gün sonra silinir (docs/DATA_RETENTION.md).
            tasks.create_task(run_cleanup({"tbl_outbox": sent_events(engine, outbox)}, stop))
    finally:
        await litellm.aclose()
        await engine.dispose()


def main() -> None:
    settings = ModelWorkerSettings()
    run_worker("model-worker", settings, lambda stop: run(settings, stop))


if __name__ == "__main__":
    main()
