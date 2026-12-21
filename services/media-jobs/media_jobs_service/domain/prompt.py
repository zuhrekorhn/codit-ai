"""Görsel isteği metninin kuralları (startJob).

Metin hiçbir yere yazılmaz. Hata yalnızca kodunu taşır, metnin kendisini taşımaz: hata log'a ya da
cevaba düşse bile metin görünmez.
"""

from typing import Literal

PromptCode = Literal["empty", "too_long", "invalid"]

MAX_PROMPT_CHARS = 4000


class PromptRejectedError(Exception):
    """Metin kurallara uymuyor. Mesaj yalnızca koddur."""

    def __init__(self, code: PromptCode) -> None:
        super().__init__(code)
        self.code: PromptCode = code


def check_prompt(prompt: str, prompt_bytes: int) -> None:
    """Metin boşsa, uzunsa ya da UTF-8'e çevrilemiyorsa PromptRejectedError verir.

    prompt_bytes iş açılırken chat'in bildirdiği bayt sayısıdır. Rezervin en kötü durum tutarı
    buna göre hesaplandı, bu yüzden metin bundan uzun olamaz.
    """
    if not prompt.strip():
        raise PromptRejectedError("empty")
    if len(prompt) > MAX_PROMPT_CHARS:
        raise PromptRejectedError("too_long")
    try:
        encoded = prompt.encode("utf-8")
    except UnicodeEncodeError:
        # Tek başına vekil karakter (lone surrogate). Hata metni karakteri taşır, kullanılmaz.
        raise PromptRejectedError("invalid") from None
    if len(encoded) > prompt_bytes:
        raise PromptRejectedError("too_long")
