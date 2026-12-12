"""İş kuralı: ilk girişte profil nasıl açılır? Veritabanı ve HTTP yok."""

import pytest

from account_service.domain.profile import new_profile


@pytest.mark.parametrize(
    ("token_name", "display_name"),
    [
        ("Ayşe Yılmaz", "Ayşe Yılmaz"),
        ("  Ayşe \n Yılmaz ", "Ayşe Yılmaz"),
        (None, "Kullanıcı"),
        ("   ", "Kullanıcı"),
        ("a" * 101, "a" * 100),
    ],
)
def test_gorunen_ad_tokendaki_addan_gelir(token_name: str | None, display_name: str) -> None:
    assert new_profile("kc-1", token_name).display_name == display_name


def test_yeni_kullanici_kisisel_alaninin_sahibi_olur() -> None:
    profile = new_profile("kc-1", "Ayşe Yılmaz")

    assert (profile.workspace.kind, profile.workspace.role) == ("personal", "owner")
    assert profile.workspace.name == "Kişisel alan"
