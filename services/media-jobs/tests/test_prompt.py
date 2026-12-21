"""İstek metninin kuralları. Hata yalnızca kodu taşır, metnin kendisini taşımaz."""

import pytest

from media_jobs_service.domain.prompt import MAX_PROMPT_CHARS, PromptRejectedError, check_prompt


@pytest.mark.parametrize(
    ("prompt", "prompt_bytes", "code"),
    [
        ("", 10, "empty"),
        ("  \n\t ", 10, "empty"),
        ("a" * (MAX_PROMPT_CHARS + 1), 20_000, "too_long"),
        ("kedi \ud800", 100, "invalid"),
        ("ğğğ", 5, "too_long"),
    ],
    ids=["boş", "yalnızca boşluk", "4001 karakter", "tek vekil karakter", "bayt sınırı aşıldı"],
)
def test_kurala_uymayan_metin_reddedilir(prompt: str, prompt_bytes: int, code: str) -> None:
    with pytest.raises(PromptRejectedError) as error:
        check_prompt(prompt, prompt_bytes)
    assert error.value.code == code
    assert str(error.value) == code


@pytest.mark.parametrize(
    ("prompt", "prompt_bytes"),
    [("a" * MAX_PROMPT_CHARS, MAX_PROMPT_CHARS), ("ğğğ", 6), ("deniz kenarında kedi", 100)],
    ids=["tam 4000 karakter", "bayt sınırına eşit", "kısa"],
)
def test_kurala_uyan_metin_gecer(prompt: str, prompt_bytes: int) -> None:
    check_prompt(prompt, prompt_bytes)


def test_hatada_metin_yok() -> None:
    with pytest.raises(PromptRejectedError) as error:
        check_prompt("gizli-metin " * 400, 100)
    assert "gizli" not in repr(error.value)
    assert "gizli" not in str(error.value.args)
