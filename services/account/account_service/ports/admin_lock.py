"""Yönetici sayısını azaltan işler sırayla yapılır. Gerçek hali adapters/admin_lock.py'de."""

from contextlib import AbstractAsyncContextManager
from typing import Protocol


class AdminLock(Protocol):
    def hold(self) -> AbstractAsyncContextManager[None]:
        """Blok bitene kadar başka bir süreç aynı kilidi alamaz, sırasını bekler."""
        ...
