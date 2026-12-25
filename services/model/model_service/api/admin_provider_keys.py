"""Sağlayıcı anahtarının uçları, yalnızca admin çağırır (contracts/openapi/model.yaml).

Anahtar gelir ama hiçbir cevapta geri dönmez.
"""

import uuid
from datetime import datetime
from typing import Any, Self

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, SecretStr, model_validator

from model_service.api.admin_common import CurrentActor, problems
from model_service.api.admin_providers import ProviderChangeBody
from model_service.application.manage_provider_keys import ManageProviderKeys
from model_service.domain.provider_key import (
    KeyAccess,
    KeyChanges,
    KeyProvider,
    ProviderConnection,
    ProviderKey,
    SavedKey,
)

_NO_KEY: dict[int | str, dict[str, Any]] = {404: {"description": "Anahtar yok."}}


class ProviderKeyBody(BaseModel):
    # Fazla alan reddedilir: adres gibi bir alan sessizce yok sayılmasın.
    model_config = ConfigDict(extra="forbid")

    api_key: SecretStr


class NewProviderKeyBody(ProviderKeyBody):
    name: str


class ProviderKeyChangesBody(BaseModel):
    """Yalnızca gönderilen alanlar değişir. Varsayılan değerler kullanılmaz."""

    model_config = ConfigDict(extra="forbid")

    name: str = ""
    api_key: SecretStr = SecretStr("")
    is_active: bool = True
    close_models: bool = False

    @model_validator(mode="after")
    def _has_a_change(self) -> Self:
        if not self.model_fields_set - {"close_models"}:
            raise ValueError("en az bir alan gerekli")
        return self

    def changes(self) -> KeyChanges:
        sent = self.model_fields_set
        key = self.api_key.get_secret_value().strip()
        return KeyChanges(
            name=self.name if "name" in sent else None,
            key=ProviderKey(key) if "api_key" in sent else None,
            is_active=self.is_active if "is_active" in sent else None,
        )


class ProviderKeyModelsBody(BaseModel):
    key_id: uuid.UUID
    model_ids: list[uuid.UUID]
    closed_model_ids: list[uuid.UUID]

    @classmethod
    def of(cls, access: KeyAccess) -> Self:
        return cls(
            key_id=access.key_id,
            model_ids=list(access.opened),
            closed_model_ids=list(access.closed),
        )


class KeyModelBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_open: bool
    close_models: bool = False


class ProviderKeyModelsList(BaseModel):
    items: list[ProviderKeyModelsBody]


class SavedProviderKeyBody(BaseModel):
    id: uuid.UUID
    name: str
    saved_at: datetime | None
    is_active: bool
    is_refused: bool

    @classmethod
    def of(cls, key: SavedKey) -> Self:
        return cls(
            id=key.id,
            name=key.name,
            saved_at=key.saved_at,
            is_active=key.is_active,
            is_refused=key.is_refused,
        )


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
            409: {"description": "Boş yer yok, ad kullanılıyor ya da anahtar kayıtlı."},
            422: {"description": "Ad ya da anahtar geçersiz."},
        },
    )
    async def add_key(
        actor: CurrentActor, provider: KeyProvider, body: NewProviderKeyBody
    ) -> ProviderConnectionBody:
        with problems():
            key = ProviderKey(body.api_key.get_secret_value().strip())
            return ProviderConnectionBody.of(await keys.add(actor, provider, body.name, key))

    @router.patch(
        "/{provider}/keys/{key_id}",
        operation_id="adminUpdateProviderKey",
        responses={
            **_NO_KEY,
            409: {"description": "Ad ya da anahtar kullanılıyor, modeller kapanır."},
        },
    )
    async def update_key(
        actor: CurrentActor, provider: KeyProvider, key_id: uuid.UUID, body: ProviderKeyChangesBody
    ) -> ProviderConnectionBody:
        with problems():
            connection = await keys.update(
                actor, provider, key_id, body.changes(), close_models=body.close_models
            )
            return ProviderConnectionBody.of(connection)

    @router.delete(
        "/{provider}/keys/{key_id}",
        operation_id="adminDeleteProviderKey",
        responses={**_NO_KEY, 409: {"description": "Modeller kapanır."}},
    )
    async def delete_key(
        actor: CurrentActor, provider: KeyProvider, key_id: uuid.UUID, close_models: bool = False
    ) -> ProviderConnectionBody:
        with problems():
            connection = await keys.remove(actor, provider, key_id, close_models=close_models)
            return ProviderConnectionBody.of(connection)

    @router.get("/{provider}/key-models", operation_id="adminListProviderKeyModels")
    async def key_models(provider: KeyProvider) -> ProviderKeyModelsList:
        found = await keys.models_of(provider)
        return ProviderKeyModelsList(items=[ProviderKeyModelsBody.of(one) for one in found])

    @router.put(
        "/{provider}/keys/{key_id}/models/{model_id}",
        operation_id="adminSetProviderKeyModel",
        status_code=204,
        responses={
            404: {"description": "Anahtar ya da model yok."},
            409: {"description": "Model kapanır ya da anahtar bu modeli açmıyor."},
        },
    )
    async def set_model(
        actor: CurrentActor,
        provider: KeyProvider,
        key_id: uuid.UUID,
        model_id: uuid.UUID,
        body: KeyModelBody,
    ) -> None:
        with problems():
            await keys.set_model(
                actor,
                provider,
                key_id,
                model_id,
                is_open=body.is_open,
                close_models=body.close_models,
            )

    @router.put(
        "/{provider}/key",
        operation_id="adminSetProviderKey",
        responses={
            409: {"description": "Anahtar başka bir yuvada kayıtlı."},
            422: {"description": "Anahtar geçersiz."},
        },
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
