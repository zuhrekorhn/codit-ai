"""Denetim konularının ayarı. Gerçek hali adapters/moderation_topics.py'de (PostgreSQL)."""

from typing import Protocol

from model_service.domain.moderation_topic import ModerationTopic


class ModerationTopics(Protocol):
    async def all(self) -> list[ModerationTopic]:
        """Bütün konular, önce kanala sonra konuya göre sıralı.

        Her konunun kademeleri de eşikleriyle birlikte gelir. Konular kurulumda açılır ve
        silinmez, bu yüzden liste hiç boş dönmez.
        """
        ...
