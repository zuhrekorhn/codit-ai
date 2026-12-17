"""Başlangıç verisi: LiteLLM'deki sahte modeller, fiyatları ve yönlendirme kuralları.

Boş bir kataloğu bu komut doldurur:
    python -m model_service.seed

Migration'dan ayrı bir komuttur, çünkü migration canlıda da çalışır ve sahte model canlıya
gitmemelidir. Kimlikler sabittir. Komut tekrar çalışınca var olan kayda dokunmaz, böylece
elle yapılan değişiklik (ör. kurala yazılan gerçek model) ezilmez.
"""

import logging
from dataclasses import dataclass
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


@dataclass(frozen=True)
class FakeModel:
    id: UUID
    price_id: UUID
    # LiteLLM'deki ad (infra/litellm/config.yaml).
    name: str
    display_name: str
    is_active: bool


# Kurallar yalnızca ilkini gösterir. Kapalı olanlar yavaş akışı ve hataları denemek içindir
# (infra/fake-provider). Gerekince panelden açarım, yoksa kullanıcının listesinde görünürlerdi.
FAKE_MODELS = [
    FakeModel(FAKE_MODEL_ID, FAKE_PRICE_ID, "fake-chat", "Örnek model", is_active=True),
    FakeModel(
        UUID("5e1d0000-0000-4000-8000-00000000000b"),
        UUID("5e1d0000-0000-4000-8000-00000000000c"),
        "fake-detailed",
        "Ayrıntılı örnek model",
        is_active=True,
    ),
    FakeModel(
        UUID("5e1d0000-0000-4000-8000-000000000005"),
        UUID("5e1d0000-0000-4000-8000-000000000006"),
        "fake-slow",
        "Yavaş sahte model",
        is_active=False,
    ),
    FakeModel(
        UUID("5e1d0000-0000-4000-8000-000000000007"),
        UUID("5e1d0000-0000-4000-8000-000000000008"),
        "fake-error",
        "Hata veren sahte model",
        is_active=False,
    ),
    FakeModel(
        UUID("5e1d0000-0000-4000-8000-000000000009"),
        UUID("5e1d0000-0000-4000-8000-00000000000a"),
        "fake-cut",
        "Yarıda kesilen sahte model",
        is_active=False,
    ),
    FakeModel(
        UUID("5e1d0000-0000-4000-8000-00000000000d"),
        UUID("5e1d0000-0000-4000-8000-00000000000e"),
        "fake-busy-pair",
        "Bir hesabı dolu sahte model",
        is_active=False,
    ),
    FakeModel(
        UUID("5e1d0000-0000-4000-8000-00000000000f"),
        UUID("5e1d0000-0000-4000-8000-000000000010"),
        "fake-down-pair",
        "Bir hesabı çökmüş sahte model",
        is_active=False,
    ),
]
RULE_IDS = {
    "default": UUID("5e1d0000-0000-4000-8000-000000000003"),
    "trial": UUID("5e1d0000-0000-4000-8000-000000000004"),
}
STARTED_AT = datetime(2026, 12, 1, tzinfo=UTC)


def seed(connection: Connection) -> None:
    """Eksik kayıtları ekler. Transaction'ı çağıran açar ve kapatır."""
    for model in FAKE_MODELS:
        connection.execute(
            insert(models)
            .values(
                id=model.id,
                code=model.name,
                display_name=model.display_name,
                # LiteLLM'de openai/<ad> olarak tanımlı (infra/litellm/config.yaml).
                provider="openai",
                gateway="litellm",
                gateway_model_name=model.name,
                kind="text",
                capabilities=[],
                context_window=128_000,
                max_output_tokens=4_096,
                status="active" if model.is_active else "inactive",
                activated_at=STARTED_AT,
                deactivated_at=None if model.is_active else STARTED_AT,
            )
            .on_conflict_do_nothing(index_elements=[models.c.id])
        )
        # Fiyat bilerek sıfır değil, yoksa maliyet ve kredi akışı sahte modelle denenemezdi.
        # USD mikro-cent: 1 milyon token için giriş 3 $, çıkış 15 $.
        connection.execute(
            insert(model_prices)
            .values(
                id=model.price_id,
                model_id=model.id,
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
