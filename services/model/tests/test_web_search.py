"""Kaynak adreslerinin süzülmesi (ADR 0017)."""

import pytest

from model_service.domain.web_search import WebSource


@pytest.mark.parametrize(
    ("sent", "kept"),
    [
        ("https://a.com/x?utm_source=openai", "https://a.com/x"),
        ("https://a.com/x?id=1&utm_source=openai&b=%C3%A7#k", "https://a.com/x?id=1&b=%C3%A7#k"),
        ("http://a.com", "http://a.com"),
    ],
)
def test_izleme_parametresi_silinir_adresin_kalani_degismez(sent: str, kept: str) -> None:
    assert WebSource.of(sent, "Başlık") == WebSource(kept, "Başlık")


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "data:text/html,a",
        "ftp://a.com/x",
        "//a.com/x",
        "https://",
        "https://banka.com@kotu.com/",
        "https://a.com/x y",
        "https://a.com/\nx",
        "https://[bozuk/",
        "https://a.com/" + "x" * 2048,
        "",
    ],
)
def test_guvenli_olmayan_adres_kaynak_sayilmaz(url: str) -> None:
    assert WebSource.of(url, "Başlık") is None


def test_baslik_tek_satira_iner_kisalir_ve_bossa_site_adi_yazilir() -> None:
    long = WebSource.of("https://a.com", " Bir\n  iki " + "x" * 400)
    unnamed = WebSource.of("https://www.a.com/x", "  ")

    assert long is not None
    assert long.title.startswith("Bir iki x")
    assert len(long.title) == 300
    assert unnamed == WebSource("https://www.a.com/x", "www.a.com")
