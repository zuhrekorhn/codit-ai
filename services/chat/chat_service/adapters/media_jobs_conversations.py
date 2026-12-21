"""media-jobs'un görselli sohbet listesi (listConversationsWithMedia, ports/media_conversations.py).

Sözleşmesi contracts/openapi/media-jobs.yaml.
"""

import logging
import uuid
from datetime import datetime
from urllib.parse import urlencode

from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError
from pydantic import BaseModel, ValidationError

from chat_service.ports.media_conversations import (
    MediaConversation,
    MediaConversationPage,
    MediaJobsUnavailableError,
)

logger = logging.getLogger(__name__)

PAGE_SIZE = 500


class _Item(BaseModel):
    conversation_id: uuid.UUID
    workspace_id: uuid.UUID


class _Page(BaseModel):
    items: list[_Item]
    next_cursor: str | None


class HttpMediaConversations:
    def __init__(self, client: ServiceClient) -> None:
        self._client = client

    async def page(self, created_before: datetime, cursor: str | None) -> MediaConversationPage:
        query = {"created_before": created_before.isoformat(), "limit": str(PAGE_SIZE)}
        if cursor is not None:
            query["cursor"] = cursor
        try:
            response = await self._client.get(f"/internal/conversations?{urlencode(query)}")
        except (ServiceUnavailableError, ServiceTokenError):
            raise MediaJobsUnavailableError from None
        if response.status_code != 200:
            # Yetki ya da sözleşme hatası ayarla düzelir. Karşılaştırma bir sonraki gün dener.
            logger.error("media.list_refused", extra={"status": response.status_code})
            raise MediaJobsUnavailableError
        try:
            page = _Page.model_validate_json(response.content)
        except ValidationError:
            logger.error("media.list_invalid")
            raise MediaJobsUnavailableError from None
        return MediaConversationPage(
            [MediaConversation(i.conversation_id, i.workspace_id) for i in page.items],
            page.next_cursor,
        )
