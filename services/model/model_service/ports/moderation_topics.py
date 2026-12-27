"""Denetim konularının ayarı. Gerçek hali adapters/moderation_topics.py'de (PostgreSQL)."""

from typing import Protocol

from model_service.domain.managed_model import Actor
from model_service.domain.moderation_topic import ModerationTopic


class ModerationTopics(Protocol):
    async def all(self) -> list[ModerationTopic]:
        """Bütün konular, önce kanala sonra konuya göre sıralı.

        Her konunun kademeleri de eşikleriyle birlikte gelir. Konular kurulumda açılır ve
        silinmez, bu yüzden liste hiç boş dönmez.
        """
        ...

    async def update(
        self, actor: Actor, channel: str, topic: str, is_enabled: bool | None, level: str | None
    ) -> ModerationTopic:
        """Konunun açık olup olmadığını ve hassasiyetini değiştirir, yeni halini döner.

        Yalnızca verilen alanlar değişir. Denetim kaydı aynı transaction'da yazılır; satır
        zaten istenen haldeyse kayda bir şey yazılmaz. Satır o sırada kilitli tutulur, böylece
        iki yönetici aynı anda değiştirse de kayıttaki eski değer doğru kalır.

        Kanalda o konu yoksa TopicNotFoundError fırlatır.
        """
        ...
