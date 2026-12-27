"""Başlangıç verisi: LiteLLM'deki sahte modeller, fiyatları, görselin boyut tablosu, kurallar ve ilk
sistem promptu.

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
from sqlalchemy import Connection, create_engine, select
from sqlalchemy.dialects.postgresql import insert

from model_service.adapters.tables import (
    model_image_options,
    model_prices,
    models,
    moderation_thresholds,
    moderation_topics,
    routing_rules,
    system_prompt_publications,
    system_prompts,
)
from model_service.config import ModelSettings
from model_service.domain.managed_model import SYSTEM_USER_ID as SYSTEM_USER_ID
from model_service.domain.moderation_topic import (
    CHANNELS,
    COPIED_FROM_TEXT,
    MEASURED_AT,
    MEASURED_LEVELS,
    MEASURED_WITH,
    is_supported,
    levels_for,
    starting_level,
)
from model_service.domain.system_prompt import SYSTEM_PROMPT

logger = logging.getLogger(__name__)

# Bu kayıtları bir admin girmedi. Kimin girdiği sorulunca bu sabit kimlik görünür.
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

# Sahte görsel modelleri. image kuralı yalnızca ilkini gösterir. Görseli infra/fake-provider
# üretir. Kapalı olanlar hataları denemek içindir: panelden önce etkinleştirilir, sonra görsel
# kuralına seçilir (kural yalnızca açık modeli kabul eder).
FAKE_IMAGE_MODEL_ID = UUID("5e1d0000-0000-4000-8000-000000000011")
FAKE_IMAGE_PRICE_ID = UUID("5e1d0000-0000-4000-8000-000000000012")
FAKE_IMAGE_RULE_ID = UUID("5e1d0000-0000-4000-8000-000000000013")
FAKE_IMAGE_MODELS = [
    FakeModel(
        FAKE_IMAGE_MODEL_ID,
        FAKE_IMAGE_PRICE_ID,
        "fake-image",
        "Örnek görsel modeli",
        is_active=True,
    ),
    FakeModel(
        UUID("5e1d0000-0000-4000-8000-000000000014"),
        UUID("5e1d0000-0000-4000-8000-000000000015"),
        "fake-image-no-usage",
        "Token bildirmeyen sahte görsel modeli",
        is_active=False,
    ),
    FakeModel(
        UUID("5e1d0000-0000-4000-8000-000000000016"),
        UUID("5e1d0000-0000-4000-8000-000000000017"),
        "fake-image-reject",
        "Reddeden sahte görsel modeli",
        is_active=False,
    ),
    FakeModel(
        UUID("5e1d0000-0000-4000-8000-000000000018"),
        UUID("5e1d0000-0000-4000-8000-000000000019"),
        "fake-image-slow",
        "Yavaş sahte görsel modeli",
        is_active=False,
    ),
    FakeModel(
        UUID("5e1d0000-0000-4000-8000-00000000001a"),
        UUID("5e1d0000-0000-4000-8000-00000000001b"),
        "fake-image-error",
        "Hata veren sahte görsel modeli",
        is_active=False,
    ),
    FakeModel(
        UUID("5e1d0000-0000-4000-8000-00000000001c"),
        UUID("5e1d0000-0000-4000-8000-00000000001d"),
        "fake-image-busy",
        "Meşgul sahte görsel modeli",
        is_active=False,
    ),
    FakeModel(
        UUID("5e1d0000-0000-4000-8000-00000000001e"),
        UUID("5e1d0000-0000-4000-8000-00000000001f"),
        "fake-image-cut",
        "Bağlantıyı kesen sahte görsel modeli",
        is_active=False,
    ),
    FakeModel(
        UUID("5e1d0000-0000-4000-8000-000000000020"),
        UUID("5e1d0000-0000-4000-8000-000000000021"),
        "fake-image-hang",
        "Cevap vermeyen sahte görsel modeli",
        is_active=False,
    ),
]
# Boyut tablosu: (oran, kalite) -> (genişlik, yükseklik, token). Token sayıları sahte
# sağlayıcınınkiyle aynıdır (infra/fake-provider/server.py, IMAGE_TOKENS), bu yüzden ölçülmüş.
FAKE_IMAGE_OPTIONS = {
    ("square", "low"): (1024, 1024, 272),
    ("landscape", "low"): (1536, 1024, 400),
    ("portrait", "low"): (1024, 1536, 408),
    ("square", "medium"): (1024, 1024, 1056),
    ("landscape", "medium"): (1536, 1024, 1568),
    ("portrait", "medium"): (1024, 1536, 1584),
}


def seed(connection: Connection) -> None:
    """Eksik kayıtları ekler. Transaction'ı çağıran açar ve kapatır."""
    for model in FAKE_MODELS:
        connection.execute(
            insert(models)
            .values(
                id=model.id,
                code=model.name,
                display_name=model.display_name,
                provider="fake",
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
    for model in FAKE_IMAGE_MODELS:
        _seed_image_model(connection, model)
    connection.execute(
        insert(routing_rules)
        .values(
            id=FAKE_IMAGE_RULE_ID,
            task_type="image",
            primary_model_id=FAKE_IMAGE_MODEL_ID,
            updated_by=SYSTEM_USER_ID,
        )
        .on_conflict_do_nothing(index_elements=[routing_rules.c.task_type])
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
    _seed_system_prompt(connection)
    _seed_moderation_topics(connection)


def _seed_moderation_topics(connection: Connection) -> None:
    """Tabloları migration'sız açan testler için denetim ayarları. Migration da aynısını ekler."""
    for channel in CHANNELS:
        measured = channel == "text"
        for topic in MEASURED_LEVELS:
            levels = levels_for(channel, topic)
            connection.execute(
                insert(moderation_topics)
                .values(
                    channel=channel,
                    topic=topic,
                    is_enabled=True,
                    level=starting_level(topic),
                    is_supported=is_supported(channel, topic),
                    measured_at=MEASURED_AT if measured else None,
                    measured_with=MEASURED_WITH if measured else COPIED_FROM_TEXT,
                    updated_by=SYSTEM_USER_ID,
                )
                .on_conflict_do_nothing(
                    index_elements=[moderation_topics.c.channel, moderation_topics.c.topic]
                )
            )
            for level, threshold, caught, total in levels:
                connection.execute(
                    insert(moderation_thresholds)
                    .values(
                        channel=channel,
                        topic=topic,
                        level=level,
                        threshold=threshold,
                        caught=caught if measured else 0,
                        total=total if measured else 0,
                    )
                    .on_conflict_do_nothing(
                        index_elements=[
                            moderation_thresholds.c.channel,
                            moderation_thresholds.c.topic,
                            moderation_thresholds.c.level,
                        ]
                    )
                )


def _seed_system_prompt(connection: Connection) -> None:
    """Tabloları migration'sız açan testler için ilk sürüm. Migration da aynı metni ekler."""
    connection.execute(
        insert(system_prompts)
        .values(version=1, text=SYSTEM_PROMPT.text, note="Kodda duran ilk metin.")
        .on_conflict_do_nothing(index_elements=[system_prompts.c.version])
    )
    published = connection.execute(select(system_prompt_publications.c.id).limit(1)).first()
    if published is None:
        connection.execute(insert(system_prompt_publications).values(version=1))


def _seed_image_model(connection: Connection, model: FakeModel) -> None:
    connection.execute(
        insert(models)
        .values(
            id=model.id,
            code=model.name,
            display_name=model.display_name,
            provider="fake",
            gateway="litellm",
            gateway_model_name=model.name,
            kind="image",
            capabilities=[],
            status="active" if model.is_active else "inactive",
            activated_at=STARTED_AT,
            deactivated_at=None if model.is_active else STARTED_AT,
        )
        .on_conflict_do_nothing(index_elements=[models.c.id])
    )
    # Görselde yalnızca giriş ve çıkış fiyatı olur. 1 milyon token için 5 $ ve 30 $, OpenAI'ın
    # görsel fiyatına yakın, böylece tutarlar gerçeğe benzer.
    connection.execute(
        insert(model_prices)
        .values(
            id=model.price_id,
            model_id=model.id,
            input_per_mtok=500_000_000,
            output_per_mtok=3_000_000_000,
            valid_from=STARTED_AT,
            created_by=SYSTEM_USER_ID,
        )
        .on_conflict_do_nothing(index_elements=[model_prices.c.id])
    )
    for (aspect, quality), (width, height, tokens) in FAKE_IMAGE_OPTIONS.items():
        connection.execute(
            insert(model_image_options)
            .values(
                model_id=model.id,
                aspect=aspect,
                quality=quality,
                width=width,
                height=height,
                expected_output_tokens=tokens,
                measured=True,
                updated_by=SYSTEM_USER_ID,
            )
            .on_conflict_do_nothing()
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
