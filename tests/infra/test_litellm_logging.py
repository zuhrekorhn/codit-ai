"""LiteLLM mesajın ve görselin metnini log'a yazmaz (ADR 0010, "Log")."""

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).parents[2]
CONFIG = ROOT / "infra/litellm/config.prod.yaml"
COMPOSE = ROOT / "compose.yaml"
# LiteLLM'in ayrıntılı log'u açan bayrakları. DEBUG'da isteğin gövdesi yazılır.
DEBUG_FLAGS = {"--debug", "--detailed_debug"}


def _settings() -> dict[str, Any]:
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    settings: dict[str, Any] = config["litellm_settings"]
    return settings


def _litellm_service() -> dict[str, Any]:
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    service: dict[str, Any] = compose["services"]["litellm"]
    return service


def test_mesaj_icerigi_ve_hata_mesajindaki_metin_yazilmaz() -> None:
    settings = _settings()

    assert settings["turn_off_message_logging"] is True
    assert settings["redact_messages_in_exceptions"] is True
    # set_verbose eski sürümlerin DEBUG anahtarı.
    assert not settings.get("set_verbose")


def test_veritabanina_istek_ve_harcama_kaydi_yazilmaz() -> None:
    settings = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["general_settings"]

    assert settings["disable_spend_logs"] is True
    assert settings["disable_error_logs"] is True
    assert settings["disable_spend_updates"] is True
    assert settings["store_prompts_in_spend_logs"] is False
    # Veritabanından yalnızca fiyat listesinin yenilenme aralığı okunur. Liste silinirse LiteLLM
    # modelleri ve bütün ayarları da veritabanından okur.
    assert settings["supported_db_objects"] == ["model_cost_map"]


def test_saglayici_anahtarlari_ayri_bir_anahtarla_sifrelenir() -> None:
    settings = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["general_settings"]
    environment = _litellm_service()["environment"]

    assert settings["encryption_algorithm"] == "aes-256-gcm"
    # ":?" değişken boşsa compose'u durdurur. LiteLLM boş değerde yönetici anahtarını kullanırdı.
    assert environment["LITELLM_SALT_KEY"].startswith("${LITELLM_SALT_KEY:?")
    assert environment["DISABLE_ADMIN_UI"] == "true"


def test_litellm_debug_duzeyinde_acilmaz() -> None:
    service = _litellm_service()
    environment = service.get("environment", {})

    assert "LITELLM_LOG" not in environment
    assert DEBUG_FLAGS.isdisjoint(service["command"])
