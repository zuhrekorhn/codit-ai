"""media-jobs'un dosya ayarları (config.py)."""

from pathlib import Path
from typing import Any, get_args

import pytest
import yaml
from pydantic import ValidationError

from media_jobs_service.adapters.fake_images import FAKE_BEHAVIORS
from media_jobs_service.config import MediaJobsApiSettings, StorageSettings

ROOT = Path(__file__).resolve().parents[3]

REQUIRED = {
    "MEDIA_JOBS_DATABASE_URL": "postgresql+psycopg://yok@127.0.0.1:1/yok",
    "KEYCLOAK_URL": "http://127.0.0.1:1",
    "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
    "KEYCLOAK_MEDIA_JOBS_CLIENT_SECRET": "yok",
    "MODEL_URL": "http://127.0.0.1:1",
    "BILLING_URL": "http://127.0.0.1:1",
    "MEDIA_JOBS_STORAGE_ENDPOINT": "http://127.0.0.1:1",
    "MEDIA_JOBS_STORAGE_ACCESS_KEY": "erisim-anahtari",
    "MEDIA_JOBS_STORAGE_SECRET_KEY": "gizli-anahtar",
    "MEDIA_JOBS_MASTER_KEYS": "mk1=" + "A" * 43 + "=",
    "MEDIA_JOBS_IMAGE_PROVIDER": "fake",
}


def _settings(**changes: Any) -> MediaJobsApiSettings:
    return MediaJobsApiSettings.model_validate(REQUIRED | changes)


def test_depo_ayarlarinin_varsayilanlari_yerel_depoya_uyar() -> None:
    settings = _settings()

    assert settings.storage_bucket == "media-files"
    assert settings.storage_region == "us-east-1"
    assert settings.storage_addressing_style == "path"
    assert settings.max_downloads == 12


def test_sirlar_ayarlarin_yazisinda_gorunmez() -> None:
    text = repr(_settings())

    assert "gizli-anahtar" not in text
    assert "erisim-anahtari" not in text
    assert "A" * 43 not in text


@pytest.mark.parametrize("value", [0, 16])
def test_indirme_siniri_depo_cagrilarinin_toplamindan_kucuk_olmali(value: int) -> None:
    with pytest.raises(ValidationError):
        _settings(MEDIA_JOBS_MAX_DOWNLOADS=value)


def test_bilinmeyen_adres_bicimi_kabul_edilmez() -> None:
    with pytest.raises(ValidationError):
        _settings(MEDIA_JOBS_STORAGE_ADDRESSING_STYLE="auto")


def test_compose_dosya_ayarlarinin_hepsini_verir() -> None:
    """compose'daki ad ayardakiyle aynı değilse servis varsayılanla ya da hiç açılmaz."""
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    environment = compose["services"]["media-jobs"]["environment"]
    required = {
        str(field.validation_alias)
        for field in StorageSettings.model_fields.values()
        if field.is_required()
    }

    assert required <= environment.keys()
    assert {
        "MEDIA_JOBS_MASTER_KEYS",
        "MEDIA_JOBS_MAX_DOWNLOADS",
        "MEDIA_JOBS_IMAGE_PROVIDER",
        "MEDIA_JOBS_FAKE_IMAGE_BEHAVIOR",
        "MEDIA_JOBS_MAX_RUNNING",
    } <= environment.keys()


def test_saglayici_acikca_secilmeli_sahte_davranislar_adapterdakilerle_ayni() -> None:
    without = {key: value for key, value in REQUIRED.items() if key != "MEDIA_JOBS_IMAGE_PROVIDER"}

    with pytest.raises(ValidationError):
        MediaJobsApiSettings.model_validate(without)
    with pytest.raises(ValidationError):
        _settings(MEDIA_JOBS_IMAGE_PROVIDER="openai")
    behavior = MediaJobsApiSettings.model_fields["fake_image_behavior"].annotation
    assert get_args(behavior) == FAKE_BEHAVIORS
    assert (_settings().fake_image_behavior, _settings().max_running) == ("ok", 10)


def test_gorsel_siniri_sifir_olamaz() -> None:
    with pytest.raises(ValidationError):
        _settings(MEDIA_JOBS_MAX_RUNNING=0)
