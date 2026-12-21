"""Görselli sohbetlerin günlük karşılaştırması (contracts/events/README.md, conversation.purged).

media-jobs'ta görseli olup chat'te karşılığı olmayan sohbet kalıcı silinmiştir, olayı kaybolmuştur.
Olay yeniden yayınlanır, media-jobs görselleri siler. Olay yanlış yayınlanırsa yaşayan bir sohbetin
görselleri gider, bu yüzden karşılaştırmanın freni var.
"""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from chat_service.ports.media_conversations import (
    ConversationRecords,
    MediaConversation,
    MediaConversationList,
    MediaJobsUnavailableError,
)

logger = logging.getLogger(__name__)

RECONCILE_EVERY = timedelta(days=1)
# Son işi bundan yeni sohbet chat'te henüz yazılmamış olabilir.
CHECKED_AFTER = timedelta(days=1)
# Bir turda yeniden yayınlanan en fazla olay. Kalanı ertesi gün yayınlanır.
MAX_REPUBLISHED = 100
# Listedeki sohbetlerin bu oranından fazlası eksikse chat'in veritabanı yanlış olabilir.
MAX_MISSING_SHARE = 0.5
# Oran ancak bu kadar sohbetle anlam taşır.
MIN_LISTED_FOR_SHARE = 10


class ReconcileMediaConversations:
    """republish kapalıyken yalnızca sayar ve log'a yazar. Ayar: CHAT_REPUBLISH_PURGED."""

    def __init__(
        self,
        media: MediaConversationList,
        records: ConversationRecords,
        *,
        republish: bool,
        now: Callable[[], datetime],
        max_republished: int = MAX_REPUBLISHED,
    ) -> None:
        self._media = media
        self._records = records
        self._republish = republish
        self._now = now
        self._max_republished = max_republished

    async def __call__(self) -> bool:
        try:
            listed, missing = await self._compare()
        except MediaJobsUnavailableError:
            logger.warning("media.reconcile_failed")
            return False
        counts = {"missing": len(missing), "listed": listed}
        if listed >= MIN_LISTED_FOR_SHARE and len(missing) > listed * MAX_MISSING_SHARE:
            logger.error("media.reconcile_stopped", extra=counts)
            return True
        logger.info("media.missing_conversations", extra=counts)
        if self._republish and missing:
            await self._records.republish(missing[: self._max_republished])
        return True

    async def _compare(self) -> tuple[int, list[MediaConversation]]:
        created_before = self._now() - CHECKED_AFTER
        listed, missing, cursor = 0, [], None
        while True:
            page = await self._media.page(created_before, cursor)
            existing = await self._records.existing(page.items)
            listed += len(page.items)
            missing += [item for item in page.items if item not in existing]
            if page.next_cursor is None:
                return listed, missing
            cursor = page.next_cursor
