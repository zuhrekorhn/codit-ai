"""Kullanıcının isteği içerik kuralına takılıyor mu (#368).

chat ve media-jobs bunu kullanıcının isteği modele gitmeden önce sorar. Ayarlar veritabanından
okunur, puanlar denetim servisinden alınır, kararı domain verir.
"""

import logging
from collections.abc import Sequence

from model_service.domain.moderation_decision import ModerationDecision, decide, outage
from model_service.domain.moderation_input import ModerationImage, ModerationUnavailableError
from model_service.ports.moderation_blocks import ModerationBlocks
from model_service.ports.moderation_gateway import ModerationGateway
from model_service.ports.moderation_topics import ModerationTopics

logger = logging.getLogger(__name__)


class CheckModeration:
    def __init__(
        self, topics: ModerationTopics, gateway: ModerationGateway, blocks: ModerationBlocks
    ) -> None:
        self._topics = topics
        self._gateway = gateway
        self._blocks = blocks

    async def __call__(
        self, channel: str, text: str | None, images: Sequence[ModerationImage]
    ) -> ModerationDecision:
        of_channel = [topic for topic in await self._topics.all() if topic.channel == channel]
        if not any(topic.is_enabled and topic.is_supported for topic in of_channel):
            # Bu kanalda bakılacak konu yok. Çağrı yapmıyorum, boş checked_topics isteğin
            # denetlenmediğini zaten söylüyor.
            return decide(of_channel, {}, outage(channel).provider_version)
        try:
            scores = await self._gateway.scores(channel, text, images)
        except ModerationUnavailableError as error:
            # Kesinti sessiz kalmamalı: metin kanalında istekler denetimsiz geçiyor demektir ve
            # bunu kimse fark etmezse gün boyu öyle çalışır. Log'a isteğin metni yazılmaz.
            logger.warning(
                "moderation.unavailable", extra={"channel": channel, "reason": str(error)}
            )
            return outage(channel)
        decision = decide(of_channel, scores.by_topic, scores.provider_version)
        if not decision.is_allowed:
            # Kayıt kararı değiştirmiyor: yazma başarısız olsa da istek yine duruyor.
            await self._blocks.write(channel, decision)
        return decision
