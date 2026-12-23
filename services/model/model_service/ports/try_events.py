"""Denemelerin harcama olayları. Gerçek hali adapters/try_events.py'de (tbl_outbox)."""

from typing import Protocol

from model_service.domain.model_try import ModelTry


class TryEvents(Protocol):
    async def start(self, attempt: ModelTry) -> None:
        """Olayı modele istek gitmeden önce yazar. Sonuç yazılmazsa olay bir süre sonra bu
        haliyle gider. Aylık sınır dolduysa yazmaz, EvalBudgetExceededError verir."""
        ...

    async def finish(self, attempt: ModelTry) -> None:
        """Sonucu olaya yazar ve olayı gönderilmeye bırakır. Yazamazsa hata vermez, çünkü ücret
        ödenmiştir ve admin sonucu görmelidir."""
        ...
