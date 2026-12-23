"""Eklenen görselleri media-jobs'tan okuyan istemci (ports/attached_files.py).

Sözleşmesi contracts/openapi/media-jobs.yaml (checkFiles, readFileForAnswer).
"""

import logging
import uuid
from collections.abc import Sequence
from typing import get_args

from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError
from pydantic import BaseModel

from chat_service.domain.completion import ImageType, LoadedImage
from chat_service.domain.history import AttachedImage

logger = logging.getLogger(__name__)

_TYPES: dict[str, ImageType] = {name: name for name in get_args(ImageType)}


class _File(BaseModel):
    file_id: uuid.UUID
    width: int
    height: int


class _Files(BaseModel):
    items: list[_File]


class HttpAttachedFiles:
    """İstemci ayrıdır. Okunamayan görseller görsel oluşturan istemcinin devresini açmamalı."""

    def __init__(self, client: ServiceClient) -> None:
        self._client = client

    async def check(
        self, workspace_id: uuid.UUID, file_ids: Sequence[uuid.UUID]
    ) -> list[AttachedImage]:
        body = {
            "workspace_id": str(workspace_id),
            "file_ids": [str(file_id) for file_id in file_ids],
        }
        try:
            response = await self._client.post("/internal/files/check", json=body)
        except ServiceTokenError as error:
            logger.error("media.token_refused")
            raise ServiceUnavailableError(self._client.service) from error
        if response.status_code != 200:
            # Yetki ya da kod hatası. Kullanıcı bunu düzeltemez, ona 503 döner.
            logger.error("media.check_files_refused", extra={"status": response.status_code})
            raise ServiceUnavailableError(self._client.service)
        files = _Files.model_validate_json(response.content).items
        return [AttachedImage(file.file_id, file.width, file.height) for file in files]

    async def read(self, workspace_id: uuid.UUID, file_id: uuid.UUID) -> LoadedImage | None:
        reason: int | str
        try:
            response = await self._client.get(
                f"/internal/workspaces/{workspace_id}/files/{file_id}/content"
            )
            content_type = _TYPES.get(response.headers.get("content-type", ""))
            if response.status_code == 200 and content_type is not None:
                return LoadedImage(content_type, response.content)
            reason = response.status_code
        except (ServiceUnavailableError, ServiceTokenError) as error:
            reason = type(error).__name__
        logger.warning("media.file_not_read", extra={"file_id": str(file_id), "reason": reason})
        return None
