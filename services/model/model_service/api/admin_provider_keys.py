"""Sağlayıcı anahtarının uçları, yalnızca admin çağırır (contracts/openapi/model.yaml).

Anahtar gelir ama hiçbir cevapta geri dönmez.
"""

import uuid
from datetime import datetime
from typing import Self

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, SecretStr

from model_service.api.admin_common import CurrentActor, problems
from model_service.api.admin_providers import ProviderChangeBody
from model_service.application.manage_provider_keys import ManageProviderKeys
from model_service.domain.provider_key import (
    KeyProvider,
    ProviderConnection,
    ProviderKey,
    SavedKey,
)


class ProviderKeyBody(BaseModel):
    # Fazla alan reddedilir: adres gibi bir alan sessizce yok sayılmasın.
    model_config = ConfigDict(extra="forbid")

    api_key: SecretStr


class NewProviderKeyBody(ProviderKeyBody):
    name: str


class SavedProviderKeyBody(BaseModel):
    id: uuid.UUID
    name: str
    saved_at: datetime | None

    @classmethod
    def of(cls, key: SavedKey) -> Self:
        return cls(id=key.id, name=key.name, saved_at=key.saved_at)


class ProviderConnectionBody(BaseModel):
    provider: KeyProvider
    is_connected: bool
    connected_at: datetime | None
    keys: list[SavedProviderKeyBody]

    @classmethod
    def of(cls, connection: ProviderConnection) -> Self:
        return cls(
            provider=connection.provider,
            is_connected=connection.is_connected,
            connected_at=connection.connected_at,
            keys=[SavedProviderKeyBody.of(key) for key in connection.keys],
        )


class ProviderConnectionList(BaseModel):
    items: list[ProviderConnectionBody]


def admin_provider_keys_router(keys: ManageProviderKeys) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/providers", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("", operation_id="adminListProviders")
    async def list_providers() -> ProviderConnectionList:
        connections = await keys.all()
        return ProviderConnectionList(items=[ProviderConnectionBody.of(one) for one in connections])

    @router.post(
        "/{provider}/keys",
        operation_id="adminAddProviderKey",
        status_code=201,
        responses={
            409: {"description": "Boş yer yok ya da ad kullanılıyor."},
            422: {"description": "Ad ya da anahtar geçersiz."},
        },
    )
    async def add_key(
        actor: CurrentActor, provider: KeyProvider, body: NewProviderKeyBody
    ) -> ProviderConnectionBody:
        with problems():
            key = ProviderKey(body.api_key.get_secret_value().strip())
            return ProviderConnectionBody.of(await keys.add(actor, provider, body.name, key))

    @router.put(
        "/{provider}/key",
        operation_id="adminSetProviderKey",
        responses={422: {"description": "Anahtar geçersiz."}},
    )
    async def set_key(
        actor: CurrentActor, provider: KeyProvider, body: ProviderKeyBody
    ) -> ProviderConnectionBody:
        with problems():
            key = ProviderKey(body.api_key.get_secret_value().strip())
            return ProviderConnectionBody.of(await keys.connect(actor, provider, key))

    @router.delete(
        "/{provider}/key",
        operation_id="adminRemoveProviderKey",
        responses={409: {"description": "Sağlayıcının modelleri kurallarda kullanılıyor."}},
    )
    async def remove_key(actor: CurrentActor, provider: KeyProvider) -> ProviderChangeBody:
        with problems():
            return ProviderChangeBody.of(await keys.disconnect(actor, provider))

    return router
