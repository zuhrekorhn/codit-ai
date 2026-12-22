"""Fiyat listelerindeki dolar tutarları. Katalogda hepsi tam sayı USD mikro-cent durur."""

from decimal import Decimal

# Dolardan mikro-cente (10^8), bir milyon token için 10^6 kat daha.
MICRO_CENTS = 10**8
PER_MTOK = 10**6 * MICRO_CENTS


def whole(dollars: Decimal | int | None, factor: int) -> int | None:
    """Dolar tutarının mikro-cent hali. Tam sayı çıkmıyorsa yuvarlanmaz, bilinmiyor sayılır."""
    if dollars is None:
        return None
    amount = Decimal(dollars) * factor
    return int(amount) if amount == amount.to_integral_value() else None
