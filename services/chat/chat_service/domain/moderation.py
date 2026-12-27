"""İçerik denetiminin kararı (#368)."""

from dataclasses import dataclass

# Kendine zarar verme konusunda arayüz yardım bilgisi de gösteriyor, o yüzden ayrı kod dönüyor.
# Başka hiçbir konu için ayrı kod yok: kullanıcıya hangi konuya takıldığı söylenmiyor.
SELF_HARM = "self_harm"
BLOCKED_CODE = "content_blocked"
SELF_HARM_CODE = "content_blocked_self_harm"


@dataclass(frozen=True)
class ModerationVerdict:
    is_allowed: bool
    # Engellendiyse eşiği aşan konu. Kullanıcıya söylenmez, yalnızca kodu seçer.
    topic: str | None
    # Denetim cevap vermediyse doğru. O zaman is_allowed de doğrudur: metin geçer.
    is_unavailable: bool

    @property
    def error_code(self) -> str:
        return SELF_HARM_CODE if self.topic == SELF_HARM else BLOCKED_CODE


ALLOWED = ModerationVerdict(is_allowed=True, topic=None, is_unavailable=False)
UNAVAILABLE = ModerationVerdict(is_allowed=True, topic=None, is_unavailable=True)


class ContentBlockedError(Exception):
    """İstek içerik denetimine takıldı, modele gitmedi."""


class SelfHarmBlockedError(Exception):
    """Aynısı, kendine zarar verme konusunda. Arayüz ayrıca yardım bilgisi gösterir."""


def raise_if_blocked(verdict: ModerationVerdict) -> None:
    if verdict.is_allowed:
        return
    if verdict.topic == SELF_HARM:
        raise SelfHarmBlockedError
    raise ContentBlockedError
