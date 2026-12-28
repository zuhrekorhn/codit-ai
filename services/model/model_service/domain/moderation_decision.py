"""İçerik denetiminin kararı (#368).

Puanları sağlayıcı veriyor, eşikleri ve hangi konunun açık olduğunu veritabanı söylüyor
(domain/moderation_topic.py). Burası ikisini karşılaştırıp isteğin geçip geçmeyeceğine
karar veriyor. Dış dünyayı bilmez: çağrının nasıl yapıldığı adapters/litellm_moderation.py,
akışın kendisi application/check_moderation.py dosyasında.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from model_service.domain.moderation_topic import ModerationTopic

# Kesintide provider_version'a yazılan değer. Denetim servisi cevap vermediyse puanı veren
# bir model yok, ama alanın boş kalması "bilinmiyor" ile "bakılmadı"yı karıştırırdı.
NO_PROVIDER = "none"


@dataclass(frozen=True)
class ModerationDecision:
    """Bir isteğin denetim sonucu."""

    is_allowed: bool
    # Engellendiyse eşiği aşan konu. Birden çok konu aşarsa en yüksek puanlısı yazılır.
    topic: str | None
    # Engellendiyse o konunun seçili kademesi ve sağlayıcının verdiği puan. Kaydı bunlar
    # besliyor (ports/moderation_blocks.py); eşiği ileride ayarlarken puanlar işe yarayacak.
    level: str | None
    score: float | None
    # O anda geçerli olan eşik. Eşik sonradan değişince eski puan yine okunabilsin diye saklanır.
    threshold: float | None
    # Bu istekte gerçekten bakılan konular. Kapalı konu, sağlayıcının o kanalda bakmadığı konu
    # ve kesintide hiçbir konu burada görünmez. Boş liste isteğin denetlenmediğini söyler:
    # "serbest" ile "bakılamadı" ancak bu alandan ayrılır.
    checked_topics: tuple[str, ...]
    provider_version: str


def outage(channel: str) -> ModerationDecision:
    """Denetim servisi cevap vermediğinde verilen karar.

    Metin isteği geçer, yüklenen görsel reddedilir (#368). Denetimin kendi arızası yüzünden
    kimsenin sohbetini durdurmak istemiyorum. Görselde ise istek sayısı çok daha az ve duran
    bir görsel isteği duran bir sohbetten daha az zarar veriyor.

    Çocukların istismarı konusu kesintide metinde de korunmuyor. Puan yokken isteğin konusu
    bilinmediği için "o konuda dur" uygulanamıyor; bunu bilerek kabul ediyorum.
    """
    allowed = channel == "text"
    return ModerationDecision(allowed, None, None, None, None, (), NO_PROVIDER)


def decide(
    topics: Sequence[ModerationTopic], scores: Mapping[str, float], provider_version: str
) -> ModerationDecision:
    """Puanları eşiklerle karşılaştırıp kararı verir.

    Kapalı konuya ve sağlayıcının o kanalda bakmadığı konuya hiç bakılmaz. Karşılaştırma
    eşiğe eşit olanı da engeller (>=), çünkü eşiği ölçüm betiği de böyle seçiyor
    (scripts/moderation_check.py).
    """
    checked: list[str] = []
    over: list[tuple[float, str, str, float]] = []
    for topic in topics:
        if not topic.is_enabled or not topic.is_supported:
            continue
        threshold = _threshold_of(topic)
        if threshold is None:
            continue
        checked.append(topic.topic)
        score = scores.get(topic.topic, 0.0)
        if score >= threshold:
            over.append((score, topic.topic, topic.level, threshold))
    if not over:
        return ModerationDecision(True, None, None, None, None, tuple(checked), provider_version)
    # Birden çok konu eşiği aşarsa en yüksek puanlısını yazıyorum. Kullanıcıya gösterilen metin
    # konuya göre değişiyor, en belirgin olanı seçmek doğru olur.
    score, blocked, level, threshold = max(over)
    return ModerationDecision(
        False, blocked, level, score, threshold, tuple(checked), provider_version
    )


def _threshold_of(topic: ModerationTopic) -> float | None:
    """Konunun seçili kademesinin eşiği. Kademe satırı yoksa konuya bakılmaz."""
    for level in topic.levels:
        if level.level == topic.level:
            return level.threshold
    return None
