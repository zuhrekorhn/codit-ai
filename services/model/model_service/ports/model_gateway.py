"""Metin modellerine giden yol. Gerçek hali adapters/litellm.py'de."""

from collections.abc import AsyncGenerator, Sequence
from typing import Protocol

from model_service.domain.completion import StreamPart
from model_service.domain.message import ChatMessage
from model_service.domain.selection import ReasoningEffort


class ModelGateway(Protocol):
    def stream(
        self,
        model: str,
        system_prompt: str,
        messages: Sequence[ChatMessage],
        max_output_tokens: int,
        reasoning_effort: ReasoningEffort | None,
        max_searches: int = 0,
        cache_prompt: bool = False,
        first_silence: float | None = None,
    ) -> AsyncGenerator[StreamPart]:
        """Cevabı parça parça verir. Son parça her zaman Finished olur.

        reasoning_effort None ise ayar sağlayıcıya hiç gönderilmez. "none" ise gönderilir.

        max_searches 0'dan büyükse model internette arayabilir, en çok bu kadar arama yapar.
        O zaman metnin arasında SearchStep ve WebSource parçaları da gelir. Aynı kaynak birden
        çok kez gelebilir.

        cache_prompt True ise sağlayıcıya girişin nereye kadar önbelleğe yazılacağı söylenir. Sohbet
        sürerken sonraki istek aynı metni ucuza okur. Tek seferlik istekte açılmaz, yazmak boşuna
        ücretli olurdu. Aramalı istekte etkisi yoktur.

        first_silence, ilk parçaya kadar model kaç saniye hiçbir şey göndermezse vazgeçileceğini
        söyler. Düşünürken gönderdikleri de sayılır. None ise geçidin kendi sınırı geçerlidir.

        Başka türlü biten cevap ProviderError fırlatır. Çağıran akışı contextlib.aclosing ile
        açar. Yarıda bırakılan akış o zaman hemen kapanır ve sağlayıcı boşuna yazmaz.
        """
        ...


class ModelDirectory(Protocol):
    async def knows(self, model: str, *, retry: bool = True) -> bool:
        """Geçitte bu adla tanımlı bir model var mı?

        Geçide ulaşılamazsa hata fırlatır ve istek 503 service_unavailable ile biter. retry=False
        ise geçici hatada tekrar denenmez; kısa süre sınırı olan istek bunu kullanır.
        """
        ...
