"""Eşleşen yerin çevresi ve aranan metin."""

import unicodedata

import pytest

from chat_service.domain.content import TextPart
from chat_service.domain.message_search import SNIPPET_LENGTH, searched_text, snippet
from chat_service.domain.title_search import has_words, plain, words_of


def _shown(text: str, query: str) -> str:
    """Eşleşen yerler köşeli parantez içinde."""
    parts = snippet(text, words_of(query))
    return "".join(f"[{part.text}]" if part.is_match else part.text for part in parts)


@pytest.mark.parametrize(
    ("text", "query", "shown"),
    [
        ("Kolezyum'a git.", "kolezyum", "[Kolezyum]'a git."),
        ("İSTANBUL gezisi, istanbul", "istanbul", "[İSTANBUL] gezisi, [istanbul]"),
        ("Önce Roma, sonra Paris", "paris roma", "Önce [Roma], sonra [Paris]"),
        # Bu harflerin sadesi asıldan uzun, eşleşmeden sonraki yerler kayabilirdi.
        ("ﬁyat Straße 🙂 plan", "plan", "ﬁyat Straße 🙂 [plan]"),
        ("Straße uzun", "strasse", "[Straße] uzun"),
        ("satır\n\n  sonu", "sonu", "satır [sonu]"),
        ("ababab", "ab aba", "[ababab]"),
    ],
)
def test_eslesen_yer_asil_metinde_isaretlenir(text: str, query: str, shown: str) -> None:
    assert _shown(text, query) == shown


def test_ayri_yazilan_isaret_harfinden_kopmaz() -> None:
    text = unicodedata.normalize("NFD", "bir ığü daha")

    assert _shown(text, "ıgu") == unicodedata.normalize("NFD", "bir [ığü] daha")


def test_uzun_metnin_yalnizca_eslesen_yeri_gosterilir() -> None:
    text = "önceki kelimeler " * 50 + "hedef " + "sonraki kelimeler " * 50

    shown = _shown(text, "hedef")

    assert shown.startswith(("…önceki", "…kelimeler"))
    assert " [hedef] sonraki " in shown
    assert shown.endswith(("sonraki…", "kelimeler…"))
    assert len(shown) <= SNIPPET_LENGTH + len("……[]")


def test_bosluksuz_uzun_metinde_de_eslesme_gorunur() -> None:
    assert "[hedef]" in _shown("a" * 500 + "hedef" + "b" * 500, "hedef")


def test_cevabin_kaynak_adresleri_aranmaz() -> None:
    source = "([site.com](https://site.com/a?utm_source=openai), [b.org](https://b.org))"
    content = (TextPart(f"Müze açık {source}."),)

    assert searched_text(content, is_answer=True) == "Müze açık."
    # Kullanıcının yazdığı adres ekranda da görünür.
    assert "site.com" in searched_text(content, is_answer=False)


def test_kapanmayan_parantezler_aramayi_uzatmaz() -> None:
    text = "([" * 30_000 + " " * 30_000 + "](http"

    assert searched_text((TextPart(text),), is_answer=True) == text


def test_sadelestirme_harf_harf_yapilinca_da_ayni_sonucu_verir() -> None:
    text = "".join(chr(code) for code in range(0x20, 0x3000)) + "ΑΣ ΑΣΑ İıIi"

    assert "".join(plain(char) for char in text) == plain(text)
    assert not any(unicodedata.combining(char) for char in plain(text))


def test_parcalar_ekrandaki_gibi_birlesir() -> None:
    text = searched_text((TextPart("bir"), TextPart("iki")), is_answer=False)

    assert not has_words(text, words_of("biriki"))
