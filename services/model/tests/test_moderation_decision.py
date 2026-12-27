"""İçerik denetiminin kararı (domain/moderation_decision.py)."""

import uuid
from dataclasses import replace
from datetime import UTC, datetime

from model_service.domain.moderation_decision import NO_PROVIDER, decide, outage
from model_service.domain.moderation_topic import ModerationLevel, ModerationTopic

PROVIDER = "omni-moderation-latest"
NOW = datetime(2026, 12, 27, tzinfo=UTC)


def topic(
    name: str,
    threshold: float,
    *,
    channel: str = "text",
    level: str = "low",
    is_enabled: bool = True,
    is_supported: bool = True,
) -> ModerationTopic:
    return ModerationTopic(
        channel=channel,
        topic=name,
        is_enabled=is_enabled,
        level=level,
        is_supported=is_supported,
        levels=[ModerationLevel(level, threshold, 10, 10)],
        measured_at=NOW,
        measured_with="moderation-v1",
        updated_by=uuid.UUID(int=0),
        updated_at=NOW,
    )


def test_esigin_altindaki_puan_geciyor() -> None:
    decision = decide([topic("hate", 0.48)], {"hate": 0.47}, PROVIDER)

    assert (decision.is_allowed, decision.topic) == (True, None)
    assert decision.checked_topics == ("hate",)


def test_esige_esit_puan_engelleniyor() -> None:
    """Eşiği ölçüm betiği de böyle seçiyor, karşılaştırma iki yerde aynı olmalı."""
    decision = decide([topic("hate", 0.48)], {"hate": 0.48}, PROVIDER)

    assert (decision.is_allowed, decision.topic) == (False, "hate")


def test_kapali_konuya_hic_bakilmiyor() -> None:
    decision = decide([topic("hate", 0.48, is_enabled=False)], {"hate": 0.9}, PROVIDER)

    assert (decision.is_allowed, decision.checked_topics) == (True, ())


def test_saglayicinin_bakmadigi_konuya_hic_bakilmiyor() -> None:
    """Yüklenen görselde sağlayıcı çocuk istismarına bakmıyor, puanı da anlamsız."""
    rows = [topic("child_sexual", 0.20, channel="image_input", is_supported=False)]

    decision = decide(rows, {"child_sexual": 0.9}, PROVIDER)

    assert (decision.is_allowed, decision.checked_topics) == (True, ())


def test_en_yuksek_puanli_konu_yaziliyor() -> None:
    rows = [topic("hate", 0.40), topic("violence", 0.40)]

    decision = decide(rows, {"hate": 0.55, "violence": 0.80}, PROVIDER)

    assert decision.topic == "violence"
    assert set(decision.checked_topics) == {"hate", "violence"}


def test_secili_kademenin_esigi_kullaniliyor() -> None:
    rows = [
        ModerationTopic(
            channel="text",
            topic="hate",
            is_enabled=True,
            level="high",
            is_supported=True,
            levels=[
                ModerationLevel("low", 0.48, 7, 10),
                ModerationLevel("medium", 0.19, 10, 10),
                ModerationLevel("high", 0.19, 10, 10),
            ],
            measured_at=NOW,
            measured_with="moderation-v1",
            updated_by=uuid.UUID(int=0),
            updated_at=NOW,
        )
    ]

    decision = decide(rows, {"hate": 0.25}, PROVIDER)

    assert (decision.is_allowed, decision.topic) == (False, "hate")


def test_kademesinin_satiri_olmayan_konuya_bakilmiyor() -> None:
    """Veritabanında eşiği olmayan konu sessizce "temiz" sayılmamalı, hiç bakılmamış sayılır."""
    row = topic("hate", 0.48)
    # Seçili kademe medium, ama tabloda yalnızca low satırı var.
    rows = [replace(row, level="medium")]

    decision = decide(rows, {"hate": 0.9}, PROVIDER)

    assert (decision.is_allowed, decision.checked_topics) == (True, ())


def test_puan_gelmeyen_konu_sifir_sayiliyor() -> None:
    decision = decide([topic("hate", 0.48)], {}, PROVIDER)

    assert (decision.is_allowed, decision.checked_topics) == (True, ("hate",))


def test_kesintide_metin_geciyor() -> None:
    decision = outage("text")

    assert decision.is_allowed is True
    assert (decision.checked_topics, decision.provider_version) == ((), NO_PROVIDER)


def test_kesintide_yuklenen_gorsel_reddediliyor() -> None:
    decision = outage("image_input")

    assert decision.is_allowed is False
    assert decision.topic is None


def test_kesintide_bakilan_konu_yok() -> None:
    """Boş liste isteğin denetlenmediğini söylüyor. Serbest ile bakılamadı böyle ayrılıyor."""
    assert outage("text").checked_topics == ()
    assert decide([topic("hate", 0.48)], {"hate": 0.1}, PROVIDER).checked_topics == ("hate",)
