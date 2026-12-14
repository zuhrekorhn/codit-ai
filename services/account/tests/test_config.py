"""Onay ayarlarının okunması. Yanlış yazılan ya da unutulan bir ayar servisi açtırmamalı."""

import pytest
from pydantic import ValidationError

from account_service.config import AccountApiSettings
from account_service.domain.consent import ConsentDocument


def test_onay_listesi_tur_ve_surum_olarak_okunur(
    settings: AccountApiSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REQUIRED_CONSENTS", "terms:v2, privacy_notice:v1")
    monkeypatch.setenv("OPTIONAL_CONSENTS", "")

    read = AccountApiSettings(_env_file=None)

    assert read.required_consents == (
        ConsentDocument("terms", "v2"),
        ConsentDocument("privacy_notice", "v1"),
    )
    assert read.optional_consents == ()


@pytest.mark.parametrize("value", [None, "", "terms", "terms:", "cookies:v1"])
def test_zorunlu_liste_eksik_ya_da_bozuksa_servis_acilmaz(
    settings: AccountApiSettings, monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv("REQUIRED_CONSENTS")
    else:
        monkeypatch.setenv("REQUIRED_CONSENTS", value)

    with pytest.raises(ValidationError, match="REQUIRED_CONSENTS"):
        AccountApiSettings(_env_file=None)
