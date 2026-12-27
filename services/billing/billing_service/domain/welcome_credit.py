"""Yeni üyeye bir kez verilen kredinin ayarı."""

from dataclasses import dataclass


@dataclass(frozen=True)
class WelcomeCredit:
    # Kapalıyken de miktar saklanır, yeniden açılınca aynı değerle sürer.
    is_enabled: bool
    amount_millicredits: int
