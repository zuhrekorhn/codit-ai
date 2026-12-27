"""Kategori eşlemesi ile ölçümün uyumu (adapters/litellm_moderation.py).

Eşiği ölçüm betiği seçiyor, üretimdeki kararı bu eşleme veriyor. İkisi ayrışırsa eşiklerin
anlamı sessizce bozulur, o yüzden burada bağlıyorum.
"""

import json
from pathlib import Path

import pytest

from model_service.adapters.litellm_moderation import (
    REQUIRED_CATEGORIES,
    TOPIC_CATEGORIES,
    topic_scores,
)
from model_service.domain.moderation_topic import MEASURED_WITH, TOPICS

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
