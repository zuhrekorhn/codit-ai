"""Yeni üyeye bir kez verilen kredinin ayarı."""

from dataclasses import dataclass

from billing_service.domain.credit_rate import CreditsPerUsd


@dataclass(frozen=True)
class WelcomeCredit:
    # Kapalıyken de miktar saklanır, yeniden açılınca aynı değerle sürer.
    is_enabled: bool
    amount_millicredits: int
    # Yöneticinin ekranındaki oran. Ayarın parçası değildir, miktarın hangi oranla
    # yazıldığını söyler.
    credits_per_usd: CreditsPerUsd
