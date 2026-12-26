"""model servisinin ayarları."""

import pytest
from pydantic import ValidationError

from model_service.config import ModelApiSettings


def test_susma_sureleri_ayardan_degisir(
    settings: ModelApiSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (settings.fallback_silence_seconds, settings.silence_timeout_seconds) == (30, 60)

    monkeypatch.setenv("MODEL_FALLBACK_SILENCE_SECONDS", "10")
    monkeypatch.setenv("MODEL_SILENCE_TIMEOUT_SECONDS", "20")
    changed = ModelApiSettings(_env_file=None)

    assert (changed.fallback_silence_seconds, changed.silence_timeout_seconds) == (10, 20)


def test_yedek_varken_beklenen_sure_digerinden_uzun_olamaz(
    settings: ModelApiSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MODEL_FALLBACK_SILENCE_SECONDS", "61")

    with pytest.raises(ValidationError, match="MODEL_FALLBACK_SILENCE_SECONDS"):
        ModelApiSettings(_env_file=None)
