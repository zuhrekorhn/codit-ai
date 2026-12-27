"""Admin'in denetim konularını yönetmesi."""

from model_service.domain.managed_model import Actor
from model_service.domain.moderation_topic import ModerationTopic, check_change
from model_service.ports.moderation_topics import ModerationTopics


class ManageModerationTopics:
    def __init__(self, topics: ModerationTopics) -> None:
        self._topics = topics

    async def all(self) -> list[ModerationTopic]:
        return await self._topics.all()

    async def update(
        self, actor: Actor, channel: str, topic: str, is_enabled: bool | None, level: str | None
    ) -> ModerationTopic:
        check_change(topic, is_enabled, level)
        return await self._topics.update(actor, channel, topic, is_enabled, level)
