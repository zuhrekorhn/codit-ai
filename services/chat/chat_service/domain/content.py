"""Mesaj içeriği, kullanıcının gönderdiği içeriğin sınırları ve sohbet başlığı."""

from dataclasses import dataclass
from typing import Literal

MAX_PARTS = 20
MAX_CHARACTERS = 100_000
# Bir mesaja eklenebilecek görsel (ADR 0021).
MAX_IMAGES = 5
# Misafirin parasını biz ödüyoruz, bu yüzden sınırları daha dar (ADR 0014). Mesajının uzunluğu
# panelden değişir (domain/guest_settings.py).
GUEST_MAX_OUTPUT_TOKENS = 1_000
TITLE_CHARACTERS = 50
IMAGE_TITLE = "Görsel"

ContentErrorCode = Literal["empty", "too_long", "too_many_parts", "too_many_images", "invalid"]


@dataclass(frozen=True)
class TextPart:
    text: str


Content = tuple[TextPart, ...]


@dataclass(frozen=True)
class WebSource:
    """Cevabın dayandığı web sayfası. Adresi model süzer, yalnızca http ya da https olur."""

    url: str
    title: str


@dataclass(frozen=True)
class WebSearch:
    """Cevap için internette arandı. Sağlayıcı bazen kaynak vermez, liste o zaman boştur."""

    sources: tuple[WebSource, ...]


class InvalidContentError(Exception):
    """Kullanıcının içeriği sınırlara uymuyor. part, hatalı parçanın sırasıdır (0'dan başlar).

    limit yalnızca metin uzunsa doludur, izin verilen en fazla karakterdir.
    """

    def __init__(
        self, code: ContentErrorCode, part: int | None = None, *, limit: int | None = None
    ) -> None:
        super().__init__(code)
        self.code = code
        self.part = part
        self.limit = limit


def is_blank(content: Content) -> bool:
    """İçerikte boşluktan başka bir şey yok."""
    return all(not part.text.strip() for part in content)


def check_user_content(
    content: Content, max_characters: int = MAX_CHARACTERS, *, images: int = 0
) -> None:
    """Sınırlar yalnızca kullanıcının gönderdiği tek mesaja uygulanır, modelin cevabına değil.

    images eklenen görsel sayısıdır. Görsel varsa metin olmayabilir.
    """
    if not content and not images:
        raise InvalidContentError("empty")
    if images > MAX_IMAGES:
        raise InvalidContentError("too_many_images")
    if len(content) > MAX_PARTS:
        raise InvalidContentError("too_many_parts")
    for position, part in enumerate(content):
        if not part.text.strip():
            raise InvalidContentError("empty", position)
        if not _is_utf8(part.text):
            raise InvalidContentError("invalid", position)
    if sum(len(part.text) for part in content) > max_characters:
        raise InvalidContentError("too_long", limit=max_characters)


def _is_utf8(text: str) -> bool:
    """Tek başına vekil karakter (lone surrogate) JSON'da yazılabilir ama UTF-8'e çevrilemez."""
    try:
        text.encode()
    except UnicodeEncodeError:
        return False
    return True


def title_from(content: Content) -> str:
    """Sohbetin başlığı: ilk mesajın ilk 50 karakteri. Kısaltıldıysa sonunda "…" olur.

    İlk mesaj yalnızca görselse başlık "Görsel" olur.
    """
    if not content:
        return IMAGE_TITLE
    # split() satır sonlarını ve art arda gelen boşlukları da ayırır, başlık tek satır olur.
    text = " ".join(" ".join(part.text for part in content).split())
    if len(text) <= TITLE_CHARACTERS:
        return text
    # Bir karakter fazlasına bakılır: 51. karakter boşluksa 50. karakterde kelime bitmiştir.
    whole_words, space, _ = text[: TITLE_CHARACTERS + 1].rpartition(" ")
    # Hiç boşluk yoksa metin tek uzun kelimedir (ör. bir adres), ortasından kesilir.
    return (whole_words if space else text[:TITLE_CHARACTERS]) + "…"
