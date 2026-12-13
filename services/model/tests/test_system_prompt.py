"""Sistem promptunun sürümü ve uzunluğu."""

import hashlib

from model_service.domain.pricing import SYSTEM_PROMPT_TOKENS, estimate_message_tokens
from model_service.domain.system_prompt import SYSTEM_PROMPT


def test_metin_degisince_surum_de_degisir() -> None:
    """Kırmızıysa metin değişmiştir. Sürümü artır, sonra buraya yeni sürümü ve özetini yaz."""
    digest = hashlib.sha256(SYSTEM_PROMPT.text.encode()).hexdigest()

    assert (SYSTEM_PROMPT.version, digest[:16]) == ("v1", "c72fd026e4f3cd34")


def test_metin_tahminde_ayrilan_paya_sigar() -> None:
    # Sığmazsa rezerv gerçek maliyetten düşük kalabilir. Metin uzarsa pay da büyümeli.
    assert estimate_message_tokens(SYSTEM_PROMPT.text) <= SYSTEM_PROMPT_TOKENS
