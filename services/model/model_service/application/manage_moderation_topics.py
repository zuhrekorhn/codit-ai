"""Admin'in denetim konularını yönetmesi."""

from model_service.domain.moderation_topic import ModerationTopic
from model_service.ports.moderation_topics import ModerationTopics


class ManageModerationTopics:
    def __init__(self, topics: ModerationTopics) -> None:
        self._topics = topics

    async def all(self) -> list[ModerationTopic]:
        return await self._topics.all()
