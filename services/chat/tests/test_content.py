"""Kullanıcı mesajının sınırları ve başlığın ilk mesajdan oluşması."""

import pytest

from chat_service.domain.content import (
    Content,
    InvalidContentError,
    TextPart,
    check_user_content,
    title_from,
)


def _content(*texts: str) -> Content:
    return tuple(TextPart(text) for text in texts)


@pytest.mark.parametrize(
    "content",
    [
        _content("Merhaba"),
        _content(*["a"] * 20),
        _content("a" * 60_000, "b" * 40_000),
    ],
    ids=["kisa", "yirmi-parca", "yuz-bin-karakter"],
)
def test_sinirlar_icindeki_mesaj_kabul_edilir(content: Content) -> None:
    check_user_content(content)


@pytest.mark.parametrize(
    ("content", "code", "part"),
    [
        (_content(), "empty", None),
        (_content(""), "empty", 0),
        (_content("Merhaba", " \n\t"), "empty", 1),
        (_content(*["a"] * 21), "too_many_parts", None),
        (_content("a" * 60_000, "b" * 40_001), "too_long", None),
        (_content("Merhaba", "a\ud800b"), "invalid", 1),
    ],
    ids=[
        "parca-yok",
        "bos-metin",
        "yalnizca-bosluk",
        "yirmi-bir-parca",
        "bir-karakter-fazla",
        "tek-vekil-karakter",
    ],
)
def test_sinira_uymayan_mesaj_reddedilir(content: Content, code: str, part: int | None) -> None:
    with pytest.raises(InvalidContentError) as caught:
        check_user_content(content)

    assert (caught.value.code, caught.value.part) == (code, part)


def test_gorsel_varsa_metin_olmayabilir() -> None:
    check_user_content((), images=5)


def test_besten_fazla_gorsel_reddedilir() -> None:
    with pytest.raises(InvalidContentError) as caught:
        check_user_content(_content("Merhaba"), images=6)

    assert caught.value.code == "too_many_images"


def test_metinsiz_ilk_mesajin_basligi_gorseldir() -> None:
    assert title_from(()) == "Görsel"


@pytest.mark.parametrize(
    ("text", "title"),
    [
        ("Merhaba", "Merhaba"),
        ("a" * 50, "a" * 50),
        # 50. karakter "cümlesini" kelimesinin içine düşüyor, kelime başlığa girmiyor.
        (
            "Bana yarınki toplantı için kısa bir açılış cümlesini yazar mısın?",
            "Bana yarınki toplantı için kısa bir açılış…",
        ),
        # 50. karakter kelimenin son harfi, kelime olduğu gibi kalıyor.
        ("a" * 24 + " " + "b" * 25 + " devamı", "a" * 24 + " " + "b" * 25 + "…"),
        ("a" * 51, "a" * 50 + "…"),
        ("  Merhaba,\n\n  nasılsın?  ", "Merhaba, nasılsın?"),
    ],
    ids=["kisa", "tam-elli", "kelime-ortasi", "kelime-sonu", "tek-uzun-kelime", "satir-sonlari"],
)
def test_baslik_ilk_elli_karakterden_olusur(text: str, title: str) -> None:
    assert title_from(_content(text)) == title


def test_baslik_parcalari_boslukla_birlestirir() -> None:
    assert title_from(_content("Bu metni", "özetle")) == "Bu metni özetle"
