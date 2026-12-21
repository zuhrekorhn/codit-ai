"""Bir tutarın kredi karşılığı (contracts/openapi/billing.yaml, quoteCost).

Arayüz görseli oluşturmadan önce yaklaşık krediyi gösterir. Kredi birimini yalnızca billing
bildiği için çeviriyi de billing yapar. Hiçbir şey yazmaz ve çalışma alanına bakmaz.
"""

from billing_service.domain.credits import to_millicredits


def quote_cost(cost: int) -> int:
    """Kesinleştirmedeki gibi yukarı yuvarlar. Aynı tutar hep aynı krediyi alır."""
    return to_millicredits(cost)
