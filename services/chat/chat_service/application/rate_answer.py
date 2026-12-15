"""Cevabı beğenme, beğenmeme ve seçimi geri alma."""

import uuid
from dataclasses import replace

from chat_service.application.read_messages import ReadMessages
from chat_service.domain.message import CannotRateError, Rating, StoredMessage
from chat_service.domain.owner import Owner
from chat_service.ports.message_ratings import MessageRatings


class RateAnswer:
    def __init__(self, read: ReadMessages, ratings: MessageRatings) -> None:
        self._read = read
        self._ratings = ratings

    async def __call__(
        self, owner: Owner, message_id: uuid.UUID, rating: Rating | None
    ) -> StoredMessage:
        """Seçimi kaydeder ve mesajın yeni halini döner.

        Mesaj yoksa ya da başka bir alanınsa MessageNotFoundError, işaretlenemiyorsa
        CannotRateError verir.
        """
        message = await self._read.one(owner, message_id)
        # Biten cevap bir daha değişmez, bu yüzden denetimle yazma ayrı adımlar olabilir.
        if not message.can_be_rated:
            raise CannotRateError
        await self._ratings.set(message_id, rating)
        return replace(message, rating=rating)
