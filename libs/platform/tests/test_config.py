import pytest
from codit_platform.config import PlatformSettings
from pydantic import ValidationError


def test_log_duzeyi_varsayilan_olarak_info_dur(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LOG_LEVEL", raising=False)

    settings = PlatformSettings(_env_file=None)

    assert settings.log_level == "INFO"


def test_log_duzeyi_ortam_degiskeninden_okunur(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")

    settings = PlatformSettings(_env_file=None)

    assert settings.log_level == "DEBUG"


def test_yanlis_log_duzeyi_servis_acilirken_hata_verir(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "COK_FAZLA")

    with pytest.raises(ValidationError):
        PlatformSettings(_env_file=None)
