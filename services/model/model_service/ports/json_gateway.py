"""Metin modelinden belirli biçimde JSON istemenin yolu. Gerçek hali adapters/litellm.py'de."""

from collections.abc import Sequence
from typing import Any, Protocol

from model_service.domain.completion import Finished
from model_service.domain.message import ChatMessage
from model_service.domain.selection import ReasoningEffort


class JsonGateway(Protocol):
    async def ask_json(
        self,
        model: str,
        system_prompt: str,
        messages: Sequence[ChatMessage],
        max_output_tokens: int,
        reasoning_effort: ReasoningEffort | None,
        schema: dict[str, Any],
    ) -> tuple[str, Finished]:
        """Cevabın metni ve sonu. Metnin biçime uyduğu denetlenmez, çağıran okurken bakar.

        Cevap gelmezse ProviderError fırlatır.
        """
        ...
