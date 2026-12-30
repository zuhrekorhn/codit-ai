"""Yönetici işlemlerinin kaydı. Gerçek hali adapters/admin_audit.py'de (PostgreSQL)."""

import uuid
from typing import Protocol

from account_service.domain.admin_change import AdminChange, ChangeOutcome
from account_service.domain.block import Actor


class AdminAudit(Protocol):
    """Rol giriş sisteminde durduğu için kayıt değişiklikle birlikte yazılamaz (ADR 0008)."""

    async def started(self, actor: Actor, user_id: uuid.UUID, change: AdminChange) -> None:
        """Giriş sistemine yazmadan önce çağrılır. Yazılamazsa işlem hiç başlamamalıdır."""
        ...

    async def failed(
        self, actor: Actor, user_id: uuid.UUID, change: AdminChange, outcome: ChangeOutcome
    ) -> None:
        """Başlayan işlemin yarıda kaldığını yazar."""
        ...
