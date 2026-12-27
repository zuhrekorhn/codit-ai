"""1 doların ekranda kaç kredi olarak göründüğü.

Yalnızca ekrandaki sayıyı değiştirir. Defterin birimi (milikredi) sabittir, hesaplar bu
orana bakmaz.
"""

from typing import Literal

# Her birinde 1 tam kredi, tam sayı milikredidir.
CreditsPerUsd = Literal[100, 200, 500, 1000, 2000, 5000, 10000]


class CreditRateChangedError(Exception):
    """Yönetici sayıyı yazarken oran değişmiş. Yazdığı sayı artık başka bir tutardır."""
