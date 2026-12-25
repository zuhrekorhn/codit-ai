"""Kullanıcının mesajına yazdığı görsel boyutu (ADR 0022).

Boyutu bir kural okur, yapay zekâ okumaz. Kural yalnızca görsel isteğinde çalışır. Yanlış okuduğu
bir sayının ("1920x1080 monitör çiz") zararı küçüktür: görsel o orana göre çizilir ve altında
fazladan bir indirme düğmesi çıkar.
"""

import re
from dataclasses import replace

from chat_service.domain.image import ImageAspect, ImageOptions, ImageSize

# media-jobs'un kabul ettiği kenarlar (media-jobs.yaml, getFileContent).
MIN_SIDE, MAX_SIDE = 16, 4096
# "50x70 poster" santimdir, "64x64" ise yanında piksel yazıyorsa boyuttur.
MIN_SIDE_WITHOUT_UNIT = 100
# Üretilen görselin en az bu kadarı kalmalı, gerisi kırpılır.
MIN_KEPT = 1 / 3
# Bundan azı kırpılacaksa çizimi değiştirmeye gerek yoktur.
KEPT_WITHOUT_NOTE = 0.9
# Model istenen oranı aşıyor: %38 istediğimde elma yüksekliğin %46'sını kapladı. Notta daha küçük
# bir oran istenir.
NOTE_MARGIN = 0.7
# Üretilen görsellerin oranı, genişlik / yükseklik (model'in boyut tablosu).
RATIOS: dict[ImageAspect, float] = {"square": 1.0, "landscape": 1.5, "portrait": 1 / 1.5}

_NUMBER = r"(\d{1,2}\.\d{3}|\d{2,5})(?![.,]?\d)"
_PIXEL = r"(\s*(?:px|p[iıİ]ksel|pixel))?"
# Çarpı işareti (\u00d7) ve kıvrık kesme (\u2019) harfe benzediği için koduyla yazılır.
_TIMES = r"\s*[x\u00d7*]\s*"
# "800x200" ya da "800'e 200".
_JOIN = rf"(?:{_TIMES}|\s*['\u2019]?[yn]?[ea]\s+)"
_SIZE = re.compile(rf"(?<![\w.,-]){_NUMBER}{_PIXEL}{_JOIN}{_NUMBER}{_PIXEL}", re.IGNORECASE)
# Sayının ardından gelince onu boyut olmaktan çıkaranlar: üçüncü ölçü, dosya adı, başka bir birim.
# Kısa birimler tek başına durmalı, yoksa "800x200 mor elma"daki m metre sanılırdı.
_NOT_A_SIZE = re.compile(
    rf"{_TIMES}\d|\.(?:png|jpe?g|webp|gif|svg)\b|_"
    r"|\s*(?:[cmk]?m|mt|in[cç]|inch|tl|kg|gr|gram)\b"
    r"|\s*(?:metre|santim|milim|kilometre|lira|dolar|euro|ki[sş]i|adet|litre)"
    r"|\s*[₺$€\"%]",
    re.IGNORECASE,
)
_REFUSED = re.compile(r"\s+(?:boyut\w*\s+)?(?:değil|olmasın)", re.IGNORECASE)


class UnsupportedImageSizeError(Exception):
    """Yazılan boyut hazırlanamıyor. Görsel çizilmeden önce anlaşılır, kredi düşmez."""


def read_size(text: str) -> ImageSize | None:
    """Metindeki ilk boyut. Yoksa None. Hazırlanabilir olup olmadığına bakmaz."""
    for found in _SIZE.finditer(text):
        width, first_unit, height, second_unit = found.groups()
        size = ImageSize(_number(width), _number(height))
        has_unit = first_unit is not None or second_unit is not None
        if not has_unit and min(size.width, size.height) < MIN_SIDE_WITHOUT_UNIT:
            continue
        if not has_unit and _NOT_A_SIZE.match(text, found.end()):
            continue
        if _REFUSED.match(text, found.end()):
            continue
        return size
    return None


def with_typed_size(options: ImageOptions, text: str) -> ImageOptions:
    """Metinde boyut yazıyorsa onunla ve ona en yakın oranla, yazmıyorsa ayarın kendisi."""
    size = read_size(text)
    if size is None:
        return options
    sides = (size.width, size.height)
    aspect = max(RATIOS, key=lambda name: _kept(size, RATIOS[name]))
    if min(sides) < MIN_SIDE or max(sides) > MAX_SIDE or _kept(size, RATIOS[aspect]) < MIN_KEPT:
        raise UnsupportedImageSizeError
    return replace(options, aspect=aspect, size=size)


def crop_note(options: ImageOptions) -> str:
    """Görsel istemine eklenen not. Üretilen görsel kırpılmayacaksa boştur."""
    if options.size is None:
        return ""
    kept = _kept(options.size, RATIOS[options.aspect])
    if kept > KEPT_WITHOUT_NOTE:
        return ""
    is_wider = options.size.width / options.size.height > RATIOS[options.aspect]
    band, edges = ("yatay", "üstünde ve altında") if is_wider else ("dikey", "solunda ve sağında")
    return (
        f"\n\nÖnemli: Görselin yalnızca ortadaki {band} şeridi kullanılacak, bu şerit görselin"
        f" %{round(kept * NOTE_MARGIN * 100)} kadarıdır."
        " Çizimin ana konusu bütünüyle bu şeride sığsın, şeridin"
        f" {edges} yalnızca arka plan olsun. Şeridi çizgi ya da çerçeveyle gösterme."
    )


def _kept(size: ImageSize, ratio: float) -> float:
    """Bu orandaki görselden size'ın oranı kırpılınca kalan kısım, 0 ile 1 arasında."""
    change = size.width / size.height / ratio
    return min(change, 1 / change)


def _number(digits: str) -> int:
    return int(digits.replace(".", ""))
