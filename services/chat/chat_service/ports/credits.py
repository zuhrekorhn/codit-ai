"""Cevaptan önce billing'de yer ayırma. Gerçek hali adapters/billing_credits.py'de."""

import uuid
from typing import Protocol

from chat_service.domain.owner import Owner


class CreditRefusedError(Exception):
    """billing bu tutara yer vermedi. available_cost karşılanabilen tutardır (USD mikro-cent).
    0 ise kısa bir cevap da karşılanmaz."""

    def __init__(self, available_cost: int = 0) -> None:
        super().__init__()
        self.available_cost = available_cost


class InsufficientCreditError(CreditRefusedError):
    """Üyenin kredisi yetmiyor."""


class SpendingLimitedError(CreditRefusedError):
    """Günlük harcama freninde yer yok. code billing'in hata kodudur, kullanıcıya da o döner."""

    def __init__(self, code: str, available_cost: int = 0, retry_after: str | None = None) -> None:
        super().__init__(available_cost)
        self.code = code
        self.retry_after = retry_after


class WorkspaceClosedError(Exception):
    """Hesap silinmiş. Kullanıcının token'ı henüz dolmamış olabilir."""


class Credits(Protocol):
    async def is_day_full(self, owner: Owner) -> bool:
        """Günlük sınır doldu ve bu kişinin mesajı bugün geçmeyecek mi?

        Öğrenilemezse hata vermez, False döner. Asıl kararı reserve verir.
        """
        ...

    async def reserve(
        self, owner: Owner, answer_id: uuid.UUID, estimated_cost: int
    ) -> uuid.UUID | None:
        """Tahmini maliyet (USD mikro-cent) kadar yer ayırır ve kredi rezervinin kimliğini döner.

        Misafirin kredisi yoktur, yalnızca günlük frende yer ayrılır ve None döner.
        Yukarıdaki hatalardan birini verebilir.
        """
        ...

    def cancel(self, answer_id: uuid.UUID) -> None:
        """Hiç başlamayan cevabın yerini geri verir. Arkada çalışır, hata vermez ve bekletmez.

        Rezerv isteğinin cevabı gelmediyse de çağrılır, bu yüzden cevabın kimliğiyle çalışır.
        Başlayan cevabı billing olaydan öğrenir.
        """
        ...
