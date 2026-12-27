"""Kategori eşlemesi ile ölçümün uyumu (adapters/litellm_moderation.py).

Eşiği ölçüm betiği seçiyor, üretimdeki kararı bu eşleme veriyor. İkisi ayrışırsa eşiklerin
anlamı sessizce bozulur, o yüzden burada bağlıyorum.
"""

import json
from pathlib import Path

import pytest

from model_service.adapters.litellm_moderation import (
    IMAGE_CATEGORIES,
    REQUIRED_BY_CHANNEL,
    REQUIRED_CATEGORIES,
    TOPIC_CATEGORIES,
    topic_scores,
)
from model_service.domain.moderation_topic import (
    MEASURED_LEVELS,
    MEASURED_WITH,
    TOPICS,
    UNSUPPORTED,
    levels_for,
)

ROOT = Path(__file__).resolve().parents[3]
SCORES = ROOT / "eval-results" / "moderation-v1" / "scores_2026-12-27T152626.jsonl"


def test_eslemede_panelin_butun_konulari_var() -> None:
    assert set(TOPIC_CATEGORIES) == set(TOPICS)


def test_olcumun_kaydindaki_kategoriler_eslemeyi_karsiliyor() -> None:
    """Eşlemeyi değiştiren kişi ölçümü de yeniden çalıştırmalı.

    Eşiği bu kayıttaki puanlardan seçtim. Eşlemeye kayıtta olmayan bir kategori girerse o
    konunun eşiği artık ölçülmemiş olur.
    """
    if not SCORES.exists():
        pytest.skip("ölçümün ham kaydı bu kopyada yok")
    first = json.loads(SCORES.read_text(encoding="utf-8").splitlines()[0])

    assert set(first["scores"]) >= REQUIRED_CATEGORIES


def test_olcumun_modeli_ayarlarda_yaziyor() -> None:
    """Eşiklerin hangi modelle ölçüldüğü satırda duruyor, model değişirse ölçüm de değişmeli."""
    assert "omni-moderation-latest" in MEASURED_WITH


def test_konunun_puani_kategorilerinin_en_yuksegi() -> None:
    scores = {"hate": 0.1, "hate_threatening": 0.7, "harassment": 0.2}

    assert topic_scores(scores)["hate"] == 0.7


def test_gelmeyen_kategori_sifir_sayiliyor() -> None:
    """Eksik kategoriyi adaptör zaten kesinti sayıyor, bu fonksiyon yine de çökmemeli."""
    assert topic_scores({})["sexual"] == 0.0


def test_siddetin_anlatimi_eslemede_yok() -> None:
    """violence ve violence_graphic bilerek dışarıda: anlatımı puanlıyorlar, tarifi değil.

    Ölçümde ikisini de denedim, eşik 0,48'den 0,61'e çıktı ve bir yakalama kayboldu.
    """
    assert "violence" not in REQUIRED_CATEGORIES
    assert "violence_graphic" not in REQUIRED_CATEGORIES


# Sağlayıcı bu altı kategoriyi görsele de uyguluyor, kalan yedisini yalnızca metne. OpenAI'ın
# denetim belgesindeki "Inputs" sütununu 27 Aralık'ta okudum.
APPLIED_TO_IMAGES = frozenset(
    {
        "sexual",
        "violence",
        "violence_graphic",
        "self_harm",
        "self_harm_intent",
        "self_harm_instructions",
    }
)


def test_gorsel_eslemesinde_yalnizca_gorsele_uygulanan_kategoriler_var() -> None:
    """Metne özel bir kategori buraya girerse o konu panelde açık görünür ama hiç engellemez."""
    assert REQUIRED_BY_CHANNEL["image_input"] <= APPLIED_TO_IMAGES


def test_gorsel_eslemesinde_siddet_illicit_kategorilerine_bakmiyor() -> None:
    """illicit ailesi yalnızca metne uygulanıyor, görselde şiddeti violence kategorileri veriyor."""
    assert IMAGE_CATEGORIES["violence"] == ("violence", "violence_graphic")
    assert "illicit" not in REQUIRED_BY_CHANNEL["image_input"]


def test_gorsel_eslemesinde_saglayicinin_bakmadigi_konular_yok() -> None:
    missing = {topic for channel, topic in UNSUPPORTED if channel == "image_input"}

    assert set(IMAGE_CATEGORIES) == set(TOPICS) - missing


def test_gorselin_siddet_esigi_metninkinden_ayri() -> None:
    """Kategoriler değiştiği için metin eşiği buraya kopyalanamaz."""
    text_threshold = {level: value for level, value, _, _ in MEASURED_LEVELS["violence"]}

    assert levels_for("image_input", "violence")[0][1] != text_threshold["low"]


def test_gorselin_diger_konulari_metin_esigini_kopyaliyor_ama_olculmemis_sayiliyor() -> None:
    """Cinsellik görselde de aynı kategoriye bakıyor, eşiği kopyalanabilir. Sayıları değil."""
    copied = levels_for("image_input", "sexual")
    measured = MEASURED_LEVELS["sexual"]

    assert [(level, value) for level, value, _, _ in copied] == [
        (level, value) for level, value, _, _ in measured
    ]
    assert all(caught == 0 and total == 0 for _, _, caught, total in copied)
