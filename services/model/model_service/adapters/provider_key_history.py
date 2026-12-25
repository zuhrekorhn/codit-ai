"""Anahtar değişikliklerinin denetim kaydı (ports/provider_keys.py).

Kayda anahtarın son haneleri ya da özeti de yazılmaz, yalnızca kimin ne zaman hangi
adlı anahtarı değiştirdiği yazılır.
"""

from codit_platform.audit import write_audit_log
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.tables import audit_logs
from model_service.domain.managed_model import Actor
from model_service.domain.provider_key import KeyProvider
from model_service.ports.provider_keys import KeyAction


class SqlProviderKeyHistory:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def record(
        self,
        actor: Actor,
        provider: KeyProvider,
        action: KeyAction,
        key_name: str | None = None,
        model_name: str | None = None,
    ) -> None:
        names = {"key_name": key_name, "model_name": model_name}
        async with AsyncSession(self._engine) as session, session.begin():
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=actor.user_id,
                actor_roles=actor.roles,
                action=action,
                target_type="provider",
                target_id=provider,
                after={name: value for name, value in names.items() if value} or None,
            )
