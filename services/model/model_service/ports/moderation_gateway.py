"""Denetim servisine giden çağrı. Gerçek hali adapters/litellm_moderation.py'de (LiteLLM)."""

from collections.abc import Sequence
from typing import Protocol

from model_service.domain.moderation_input import ModerationImage, ModerationScores


class ModerationGateway(Protocol):
    async def scores(
        self, channel: str, text: str | None, images: Sequence[ModerationImage]
    ) -> ModerationScores:
        """Metni ve görselleri denetim servisine sorar, konu başına puanı döner.

        Metin ve görseller tek çağrıda gider, çünkü bir mesajda ikisi birden bulunabiliyor.
        Bir konunun puanı girdiler arasındaki en yüksek puandır.

        Servis cevap vermezse, zaman aşımına uğrarsa, devresi açıksa ya da cevabında beklenen
        kategorilerden biri eksikse ModerationUnavailableError fırlatır. Eksik kategori de
        kesinti sayılır: sağlayıcı bir kategoriyi yeniden adlandırırsa o konunun puanı sessizce
        sıfır görünür ve konu açık sanılırdı, oysa artık hiç denetlenmiyor olurdu.
        """
        ...
