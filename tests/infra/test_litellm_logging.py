"""LiteLLM mesajın ve görselin metnini log'a yazmaz (ADR 0010, "Log")."""

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).parents[2]
CONFIG = ROOT / "infra/litellm/config.yaml"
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


def test_litellm_debug_duzeyinde_acilmaz() -> None:
    service = _litellm_service()
    environment = service.get("environment", {})

    assert "LITELLM_LOG" not in environment
    assert DEBUG_FLAGS.isdisjoint(service["command"])
