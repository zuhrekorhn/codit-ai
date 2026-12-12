from pathlib import Path

import pytest
from codit_platform.config import PlatformSettings
from pydantic import Field, SecretStr, ValidationError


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


def test_eksik_ayar_hatasi_env_dosyasindaki_degerleri_gostermez(tmp_path: Path) -> None:
    class ServiceSettings(PlatformSettings):
        database_url: SecretStr = Field(validation_alias="OLMAYAN_DATABASE_URL")

    env_file = tmp_path / ".env"
    env_file.write_text("POSTGRES_PASSWORD=gizli-parola\n", encoding="utf-8")

    with pytest.raises(ValidationError) as error:
        ServiceSettings(_env_file=env_file)

    assert "OLMAYAN_DATABASE_URL" in str(error.value)
    assert "gizli" not in str(error.value)
