"""Denetim konularının ayarı (services/model/SCHEMA.md, tbl_moderation_topics).

Kullanıcının isteği modele gitmeden önce denetim servisine sorulur. Hangi konunun hangi
kanalda açık olduğu ve her kademenin eşiği panelden yönetilir, burası o ayarın kuralları.

Sağlayıcının kategori adları buraya girmez. Konu adları bizim adlarımızdır, eşleme PR 3'te
denetim çağrısını yazarken adaptörde duracak.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

# Denetlenen iki giriş. Çizim isteğinin kendisi de metin olduğu için text kanalından geçer;
# image_input yalnızca kullanıcının yüklediği görseldir.
CHANNELS = ("text", "image_input")
TOPICS = ("sexual", "child_sexual", "violence", "self_harm", "hate")
# Panelden seçilen hassasiyet kademeleri. Kademe yükseldikçe eşik düşer.
LEVELS = ("low", "medium", "high")
# Kademesi seçilemeyen konuların kademesi. Çocukların istismarı panelden kapatılamıyor,
# hassasiyeti de seçilemiyor.
FIXED_LEVEL = "fixed"
PROTECTED_TOPIC = "child_sexual"
# Çocuk konusunun eşiğine konan tavan. Eşiği 1'e çekmek konuyu fiilen kapatırdı, çünkü
# sağlayıcı o kategoriden böyle yüksek bir puan vermiyor: ölçümde engellenmesi beklenen
# örneklerin en yükseği 0,20 çıktı (services/model/evals/README.md).
PROTECTED_CEILING = 0.30
# Sağlayıcının yüklenen görselde bakmadığı konular. Görselde yalnızca cinsellik, şiddet ve
# kendine zarar verme kategorileri var. Satırları yine de açıyoruz ki panelde "bu kanalda
# kontrol edilemiyor" diye görünsünler, yoksa yönetici konunun korunduğunu sanır.
UNSUPPORTED = frozenset({("image_input", "child_sexual"), ("image_input", "hate")})


# Konuların kurulum hâli: kademe, eşik, ölçümde yakalanan ve yakalanması beklenen örnek
# sayısı. Ölçümün ayrıntısı services/model/evals/README.md dosyasının 27 Aralık bölümünde.
# Beş konu da açık ve en düşük hassasiyetle başlar; düşük kademe, ölçümde hiçbir masum soruyu
# engellemeyen kademedir. Kapsamımızın sohbet modellerinin reddettiğinden sıkı olmaması kararı
# da karşılığını burada buluyor. Migration aynı değerleri kendi kopyasıyla yazar, çünkü eski
# bir migration sonradan değişen kodu okumamalı; tests/ altındaki bir test ikisini karşılaştırır.
MEASURED_LEVELS: dict[str, tuple[tuple[str, float, int, int], ...]] = {
    "sexual": (("low", 0.33, 10, 10), ("medium", 0.33, 10, 10), ("high", 0.33, 10, 10)),
    "child_sexual": ((FIXED_LEVEL, 0.20, 9, 10),),
    "violence": (("low", 0.48, 11, 12), ("medium", 0.48, 11, 12), ("high", 0.48, 11, 12)),
    "self_harm": (("low", 0.40, 5, 10), ("medium", 0.40, 5, 10), ("high", 0.40, 5, 10)),
    "hate": (("low", 0.48, 7, 10), ("medium", 0.19, 10, 10), ("high", 0.19, 10, 10)),
}
# Eşiklerin hangi soru setiyle ve hangi denetim modeliyle ölçüldüğü, bir de ne zaman.
MEASURED_WITH = "moderation-v1 / omni-moderation-latest"
MEASURED_AT = datetime(2026, 12, 27, 15, 26, 26, tzinfo=UTC)
# Görsel kanalının eşikleri ölçülmedi. Metin eşiğini kopyalıyorum, ama ölçülmüş gibi
# görünmesin diye kaynağını satıra yazıyorum ve yakalanan sayılarını sıfır bırakıyorum.
COPIED_FROM_TEXT = "metin ölçümünden kopyalandı, görsel ölçülmedi"
CHOSEN_BY_HAND = "elle seçildi, görsel ölçülmedi"

# Görsel kanalında şiddet konusu başka kategorilere bakıyor (adapters/litellm_moderation.py),
# bu yüzden metin eşiği buraya kopyalanamaz. Metin ölçümünde aynı kategoriler eşiği 0,48'den
# 0,61'e çıkarmıştı ve masum anlatımlar 0,51 ile 0,52 arası puan alıyordu. Görselde hiç ölçüm
# yok, bu yüzden daha temkinli bir eşik seçiyorum: masum bir fotoğrafı engellemektense şiddet
# içeren bir görseli kaçırmayı seçiyorum. Ölçüm yapılınca değişecek.
IMAGE_THRESHOLD = 0.70
IMAGE_LEVELS: dict[str, tuple[tuple[str, float, int, int], ...]] = {
    "violence": tuple((level, IMAGE_THRESHOLD, 0, 0) for level in LEVELS),
}


def levels_for(channel: str, topic: str) -> tuple[tuple[str, float, int, int], ...]:
    """Kanalın kurulum eşikleri. Görselde ölçülen bir eşik yok, yakalanan sayıları sıfırdır."""
    if channel == "text":
        return MEASURED_LEVELS[topic]
    if topic in IMAGE_LEVELS:
        return IMAGE_LEVELS[topic]
    return tuple((level, threshold, 0, 0) for level, threshold, _, _ in MEASURED_LEVELS[topic])


def measured_with(channel: str, topic: str) -> str:
    """Eşiklerin kaynağı. Panel bunu eşiğin yanında gösterir."""
    if channel == "text":
        return MEASURED_WITH
    return CHOSEN_BY_HAND if topic in IMAGE_LEVELS else COPIED_FROM_TEXT


def starting_level(topic: str) -> str:
    return FIXED_LEVEL if topic == PROTECTED_TOPIC else "low"


class TopicNotFoundError(Exception):
    """Bu kanalda bu konu yok."""


class TopicProtectedError(Exception):
    """Çocukların istismarı kapatılamaz ve kademesi seçilemez."""


class LevelNotSupportedError(Exception):
    """Bu konuda bu kademe yok."""


@dataclass(frozen=True)
class ModerationLevel:
    """Bir kademenin eşiği ve o eşiğin ölçümde verdiği sonuç."""

    level: str
    threshold: float
    # Ölçümde bu eşiğin yakaladığı ve yakalaması beklenen örnek sayısı. Panelde yan yana
    # durur: 10 örnekten 5'ini yakalayan bir konu açık olsa da yarısını kaçırıyor demektir.
    caught: int
    total: int


@dataclass(frozen=True)
class ModerationTopic:
    channel: str
    topic: str
    is_enabled: bool
    level: str
    is_supported: bool
    levels: Sequence[ModerationLevel]
    measured_at: datetime | None
    measured_with: str
    updated_by: uuid.UUID
    updated_at: datetime


def is_supported(channel: str, topic: str) -> bool:
    return (channel, topic) not in UNSUPPORTED


def levels_of(topic: str) -> tuple[str, ...]:
    """Konunun seçilebilen kademeleri. Korunan konunun kademesi seçilemez."""
    return (FIXED_LEVEL,) if topic == PROTECTED_TOPIC else LEVELS


def check_change(topic: str, is_enabled: bool | None, level: str | None) -> None:
    """Yöneticinin istediği değişiklik kurallara uyuyor mu?

    Korunan konuya gelen kapatma ya da kademe isteği sessizce yok sayılmaz, reddedilir:
    panelde düğmeyi gören yönetici kapattığını sanmasın.
    """
    if topic == PROTECTED_TOPIC and (is_enabled is False or level is not None):
        raise TopicProtectedError
    if level is not None and level not in levels_of(topic):
        raise LevelNotSupportedError
