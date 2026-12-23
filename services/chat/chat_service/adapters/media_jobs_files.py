"""Eklenen görselleri media-jobs'tan okuyan istemci (ports/attached_files.py).

Sözleşmesi contracts/openapi/media-jobs.yaml (readFileForAnswer).
"""

import logging
import uuid
from typing import get_args

from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError

from chat_service.domain.completion import ImageType, LoadedImage

logger = logging.getLogger(__name__)

_TYPES: dict[str, ImageType] = {name: name for name in get_args(ImageType)}


class HttpAttachedFiles:
    """İstemci ayrıdır. Okunamayan görseller görsel oluşturan istemcinin devresini açmamalı."""

    def __init__(self, client: ServiceClient) -> None:
        self._client = client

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
