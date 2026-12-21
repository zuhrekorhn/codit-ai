"""Sistem promptunun metin kuralları ve sürüm biçimi."""

import pytest

from model_service.domain.pricing import SYSTEM_PROMPT_TOKENS, estimate_message_tokens
from model_service.domain.system_prompt import (
    BlankPromptError,
    PromptTooLongError,
    checked_text,
    prompt_tokens,
    version_label,
    version_number,
)


def test_satir_sonlari_tek_bicime_iner() -> None:
    assert checked_text("Bir\r\nİki\rÜç\n") == "Bir\nİki\nÜç\n"


@pytest.mark.parametrize("text", ["", "   ", "\r\n\t "])
def test_yalnizca_bosluk_olan_metin_reddedilir(text: str) -> None:
    with pytest.raises(BlankPromptError):
        checked_text(text)


def test_token_sayisi_tahminin_formuludur() -> None:
    # Panel de aynı örneklerle denenir (apps/admin): 10 + bayt / 2, yukarı yuvarlanır.
    assert [prompt_tokens(text) for text in ["a", "ab", "ç", "Merhaba\n"]] == [11, 11, 11, 14]
    assert prompt_tokens("Bir\r\nİki") == estimate_message_tokens("Bir\nİki")


def test_paya_tam_sigan_metin_kabul_edilir() -> None:
    text = "a" * ((SYSTEM_PROMPT_TOKENS - 10) * 2)

    assert prompt_tokens(checked_text(text)) == SYSTEM_PROMPT_TOKENS


def test_paya_sigmayan_metin_token_sayisiyla_reddedilir() -> None:
    text = "a" * ((SYSTEM_PROMPT_TOKENS - 10) * 2 + 1)

    with pytest.raises(PromptTooLongError) as error:
        checked_text(text)

    assert (error.value.tokens, error.value.max_tokens) == (
        SYSTEM_PROMPT_TOKENS + 1,
        SYSTEM_PROMPT_TOKENS,
    )


def test_satir_sonu_sayilmadan_once_tek_bicime_iner() -> None:
    # \r\n iki bayt, \n bir bayt. Tarayıcı \r\n gönderse de sayı aynı çıkmalı.
    text = "a\r\n" * ((SYSTEM_PROMPT_TOKENS - 10) * 2 // 2)

    assert prompt_tokens(checked_text(text)) == SYSTEM_PROMPT_TOKENS


def test_surum_numarasi_ve_adi_birbirine_cevrilir() -> None:
    assert (version_label(3), version_number("v3"), version_number("v12")) == ("v3", 3, 12)


@pytest.mark.parametrize("label", ["3", "v0", "v03", "V3", "v", "v-1", "v1.2"])
def test_gecersiz_surum_adi_taninmaz(label: str) -> None:
    assert version_number(label) is None
