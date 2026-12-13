"""Başlangıç verisi: LiteLLM'deki sahte modeller, fiyatları ve yönlendirme kuralları.

Admin paneli (Faz 4) gelene kadar kataloğu bu komut doldurur:
    python -m model_service.seed

Migration'dan ayrı bir komuttur, çünkü migration canlıda da çalışır ve sahte model canlıya
gitmemelidir. Kimlikler sabittir. Komut tekrar çalışınca var olan kayda dokunmaz, böylece
elle yapılan değişiklik (ör. kurala yazılan gerçek model) ezilmez.
"""

import logging
from datetime import UTC, datetime
from uuid import UUID

from codit_platform.db import CONNECT_TIMEOUT_SECONDS
from codit_platform.log import configure_logging
from sqlalchemy import Connection, create_engine
from sqlalchemy.dialects.postgresql import insert

from model_service.adapters.tables import model_prices, models, routing_rules
from model_service.config import ModelSettings

logger = logging.getLogger(__name__)

# Bu kayıtları bir admin girmedi. Kimin girdiği sorulunca bu sabit kimlik görünür.
SYSTEM_USER_ID = UUID(int=0)
FAKE_MODEL_ID = UUID("5e1d0000-0000-4000-8000-000000000001")
FAKE_PRICE_ID = UUID("5e1d0000-0000-4000-8000-000000000002")
# (model kimliği, fiyat kimliği, LiteLLM'deki ad, ekranda görünen ad). Kurallar yalnızca ilkini
# gösterir. Diğerleri elle seçilir, yavaş akışı ve hataları denemek içindir (infra/fake-provider).
FAKE_MODELS = [
    (FAKE_MODEL_ID, FAKE_PRICE_ID, "fake-chat", "Sahte model"),
    (
        UUID("5e1d0000-0000-4000-8000-000000000005"),
        UUID("5e1d0000-0000-4000-8000-000000000006"),
        "fake-slow",
        "Yavaş sahte model",
    ),
    (
        UUID("5e1d0000-0000-4000-8000-000000000007"),
        UUID("5e1d0000-0000-4000-8000-000000000008"),
        "fake-error",
        "Hata veren sahte model",
    ),
    (
        UUID("5e1d0000-0000-4000-8000-000000000009"),
        UUID("5e1d0000-0000-4000-8000-00000000000a"),
        "fake-cut",
        "Yarıda kesilen sahte model",
    ),
]
RULE_IDS = {
    "default": UUID("5e1d0000-0000-4000-8000-000000000003"),
    "trial": UUID("5e1d0000-0000-4000-8000-000000000004"),
}
STARTED_AT = datetime(2026, 12, 1, tzinfo=UTC)


def seed(connection: Connection) -> None:
    """Eksik kayıtları ekler. Transaction'ı çağıran açar ve kapatır."""
    for model_id, price_id, name, display_name in FAKE_MODELS:
        connection.execute(
            insert(models)
            .values(
                id=model_id,
                code=name,
                display_name=display_name,
                # LiteLLM'de openai/<ad> olarak tanımlı (infra/litellm/config.yaml).
                provider="openai",
                gateway="litellm",
                gateway_model_name=name,
                kind="text",
                capabilities=[],
                context_window=128_000,
                max_output_tokens=4_096,
                status="active",
                activated_at=STARTED_AT,
            )
            .on_conflict_do_nothing(index_elements=[models.c.id])
        )
        # Fiyat bilerek sıfır değil, yoksa maliyet ve kredi akışı sahte modelle denenemezdi.
        # USD mikro-cent: 1 milyon token için giriş 3 $, çıkış 15 $.
        connection.execute(
            insert(model_prices)
            .values(
                id=price_id,
                model_id=model_id,
                input_per_mtok=300_000_000,
                output_per_mtok=1_500_000_000,
                valid_from=STARTED_AT,
                created_by=SYSTEM_USER_ID,
            )
            .on_conflict_do_nothing(index_elements=[model_prices.c.id])
        )
    for task_type, rule_id in RULE_IDS.items():
        connection.execute(
            insert(routing_rules)
            .values(
                id=rule_id,
                task_type=task_type,
                primary_model_id=FAKE_MODEL_ID,
                updated_by=SYSTEM_USER_ID,
            )
            # Kural bir kimlikle değil görev türüyle aranır, admin onu yeniden yazmış olabilir.
            .on_conflict_do_nothing(index_elements=[routing_rules.c.task_type])
        )


def main() -> None:
    settings = ModelSettings()
    configure_logging(service="model-seed", level=settings.log_level)
    engine = create_engine(
        settings.database_url.get_secret_value(),
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )
    try:
        with engine.begin() as connection:
            seed(connection)
    finally:
        engine.dispose()
    logger.info("seed.done")


if __name__ == "__main__":
    main()
