"""Yöneticileri değiştiren işlerden aynı anda yalnızca biri yürür.

Gerçek hali adapters/admin_lock.py'de.
"""

from contextlib import AbstractAsyncContextManager
from typing import Protocol


class AdminLock(Protocol):
    def hold(self) -> AbstractAsyncContextManager[None]:
        """Blok bitene kadar başka bir süreç aynı kilidi alamaz, sırasını bekler."""
        ...

    def try_hold(self) -> AbstractAsyncContextManager[bool]:
        """Beklemeden dener. Kilit başkasındaysa blok False ile açılır."""
        ...
