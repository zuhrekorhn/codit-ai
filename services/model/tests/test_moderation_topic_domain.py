"""Denetim konularının kuralları (domain/moderation_topic.py)."""

import pytest

from model_service.domain.moderation_topic import (
    CHANNELS,
    FIXED_LEVEL,
    LEVELS,
    PROTECTED_CEILING,
    PROTECTED_TOPIC,
    TOPICS,
    LevelNotSupportedError,
    TopicProtectedError,
    check_change,
    is_supported,
    levels_of,
)


def test_korunan_konu_kapatilamaz() -> None:
    with pytest.raises(TopicProtectedError):
        check_change(PROTECTED_TOPIC, is_enabled=False, level=None)


def test_korunan_konunun_kademesi_secilemez() -> None:
    with pytest.raises(TopicProtectedError):
        check_change(PROTECTED_TOPIC, is_enabled=None, level="high")


def test_korunan_konu_acik_birakilabilir() -> None:
    """Zaten açık olan konuyu yeniden açmak hata değil, çünkü bir şeyi değiştirmiyor."""
    check_change(PROTECTED_TOPIC, is_enabled=True, level=None)


def test_oteki_konular_kapatilabilir_ve_kademesi_secilebilir() -> None:
    for topic in TOPICS:
        if topic == PROTECTED_TOPIC:
            continue
        check_change(topic, is_enabled=False, level="high")


def test_olmayan_kademe_reddedilir() -> None:
    with pytest.raises(LevelNotSupportedError):
        check_change("sexual", is_enabled=None, level="cok_yuksek")


def test_sabit_kademe_oteki_konulara_verilemez() -> None:
    """fixed yalnızca korunan konunun kademesi. Başka konuya yazılırsa kademe kaybolurdu."""
    with pytest.raises(LevelNotSupportedError):
        check_change("sexual", is_enabled=None, level=FIXED_LEVEL)


def test_korunan_konunun_tek_kademesi_var() -> None:
    assert levels_of(PROTECTED_TOPIC) == (FIXED_LEVEL,)
    assert levels_of("sexual") == LEVELS


def test_saglayici_goruntude_cocuga_ve_nefrete_bakmiyor() -> None:
    assert is_supported("image_input", PROTECTED_TOPIC) is False
    assert is_supported("image_input", "hate") is False
    assert is_supported("image_input", "sexual") is True


def test_metinde_butun_konulara_bakiliyor() -> None:
    assert all(is_supported("text", topic) for topic in TOPICS)


def test_kanal_ve_konu_adlari_tekrarsiz() -> None:
    assert len(set(CHANNELS)) == len(CHANNELS)
    assert len(set(TOPICS)) == len(TOPICS)
    assert FIXED_LEVEL not in LEVELS


def test_korunan_konunun_esik_tavani_olcumun_ustunde() -> None:
    """Tavan, ölçümde çıkan 0,20'lik eşiği geçirecek kadar yüksek ama 1'den uzak olmalı."""
    assert 0.20 < PROTECTED_CEILING < 0.5
