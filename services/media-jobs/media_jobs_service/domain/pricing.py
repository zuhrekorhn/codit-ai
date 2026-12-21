"""Token fiyatıyla tutar hesabı. Tutarlar USD mikro-cent, hep tam sayı.

model servisindeki token_cost'un kopyası (services/model/model_service/domain/pricing.py).
Servisler birbirinin kodunu import etmez (ADR 0007). İkisinin aynı sonucu verdiğini
tests/contracts/test_token_cost.py dener.
"""

TOKENS_PER_PRICE = 1_000_000


def token_cost(*parts: tuple[int, int]) -> int:
    """(token sayısı, 1 milyon token'ın fiyatı) çiftlerinin toplam maliyeti.

    Önce toplanır, sonra bir kez yukarı yuvarlanır. float kullanılmaz.
    """
    return -(-sum(tokens * price for tokens, price in parts) // TOKENS_PER_PRICE)
