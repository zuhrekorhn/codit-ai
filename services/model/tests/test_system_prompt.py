"""Sistem promptunun metin kuralları ve sürüm biçimi."""

from datetime import UTC, date, datetime

import pytest

from model_service.domain.pricing import (
    SEARCH_PROMPT_TOKENS,
    SYSTEM_PROMPT_TOKENS,
    estimate_message_tokens,
)
from model_service.domain.system_prompt import (
    LONGEST_DATE,
    BlankPromptError,
    PromptTooLongError,
    SystemPrompt,
    checked_search_text,
    checked_text,
    date_text,
    prompt_tokens,
    search_tokens,
    version_label,
    version_number,
    with_search,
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


def test_arama_bolumu_sona_eklenir_ve_bugunun_tarihini_tasir() -> None:
    prompt = SystemPrompt("v3", "Kısa yaz.", "Bugün {tarih}. Gerekirse ara.")
    # İstanbul'da gün UTC'den üç saat önce başlar.
    now = datetime(2026, 12, 21, 21, 30, tzinfo=UTC)

    assert with_search(prompt, now) == SystemPrompt(
        "v3+search", "Kısa yaz.\n\nBugün 22 Aralık 2026 Salı. Gerekirse ara."
    )


def test_arama_bolumu_olmayan_surumle_arama_yapilamaz() -> None:
    with pytest.raises(ValueError, match="v3"):
        with_search(SystemPrompt("v3", "Kısa yaz."), datetime.now(UTC))


@pytest.mark.parametrize("text", [None, "", " \r\n "])
def test_bos_arama_bolumu_yok_sayilir(text: str | None) -> None:
    assert checked_search_text(text) is None


def test_hicbir_tarih_sayimda_kullanilandan_uzun_degildir() -> None:
    start = date(2026, 1, 1).toordinal()
    days = [date.fromordinal(start + n) for n in range(28 * 366)]

    assert max(len(date_text(day).encode()) for day in days) == len(LONGEST_DATE.encode())


def test_arama_bolumunun_payi_en_uzun_tarihle_sayilir() -> None:
    room = (SEARCH_PROMPT_TOKENS - 10) * 2 - len(LONGEST_DATE.encode())
    fits = "{tarih}" + "a" * room

    assert checked_search_text(fits) == fits
    assert search_tokens(fits) == SEARCH_PROMPT_TOKENS
    with pytest.raises(PromptTooLongError) as error:
        checked_search_text(fits + "a")
    assert (error.value.field, error.value.tokens) == ("search_text", SEARCH_PROMPT_TOKENS + 1)


def test_surum_numarasi_ve_adi_birbirine_cevrilir() -> None:
    assert (version_label(3), version_number("v3"), version_number("v12")) == ("v3", 3, 12)


@pytest.mark.parametrize("label", ["3", "v0", "v03", "V3", "v", "v-1", "v1.2"])
def test_gecersiz_surum_adi_taninmaz(label: str) -> None:
    assert version_number(label) is None
