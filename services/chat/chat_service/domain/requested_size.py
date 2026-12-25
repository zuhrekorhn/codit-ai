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
# Notta her kenarda kesilecek kısımdan bu kadar fazla boşluk istenir (yüzde), çünkü model konuyu
# istenenden büyük çiziyor. Boşluk %40'ı geçmez, yoksa konuya yer kalmaz.
EXTRA_EMPTY, MAX_EMPTY = 10, 40
# Üretilen görsellerin oranı, genişlik / yükseklik (model'in boyut tablosu).
RATIOS: dict[ImageAspect, float] = {
    "square": 1.0,
    "landscape": 1.5,
    "portrait": 1 / 1.5,
    "wide": 3.0,
    "tall": 1 / 3,
}
# Her modelde bulunan oranlar. Geniş ve uzun oran modelin boyut tablosunda olmayabilir.
COMMON_ASPECTS: tuple[ImageAspect, ...] = ("square", "landscape", "portrait")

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
# Yalnızca boyut isteyen bir cümlede geçebilen sözcükler ("bunu 500x500 piksele getirir misin").
# Listede olmayan tek bir sözcük bile varsa mesaj yeni bir çizim isteği sayılır.
_RESIZE_WORD = re.compile(
    r"(?:bunu|şunu|onu|bu|son|aynı|aynısını|görseli|görselin|resmi|resmin|fotoğrafı|fotoğrafın"
    r"|boyut(?:u|unu|una|unda|ları|larına|larında)?|ölçü(?:sü|sünü|leri|lerini|lerinde)?"
    r"|yap(?:ar|sana|abilir)?|getir(?:ir|sene|ebilir)?|çevir(?:ir|sene|ebilir)?|ver(?:ir|sene|ebilir)?"
    r"|küçült(?:ür|sene|ebilir)?|büyüt(?:ür|sene|ebilir)?|değiştir(?:ir|sene|ebilir)?"
    r"|indir(?:ir|ebilir|mek)?|olsun|olarak|istiyorum|lütfen|şimdi|tam|hale|bana|peki|tamam"
    r"|de|da|m[iıuü]|m[iıuü]s[iıuü]n|y?[eaiıuü]|l[iıuü]k|l[iıuü]ğ[eaiıuü])"
)
_REFUSED = re.compile(r"\s+(?:boyut\w*\s+)?(?:değil|olmasın)", re.IGNORECASE)


class UnsupportedImageSizeError(Exception):
    """Yazılan boyut hazırlanamıyor. Görsel çizilmeden önce anlaşılır, kredi düşmez."""


def read_size(text: str) -> ImageSize | None:
    """Metindeki ilk boyut. Yoksa None. Hazırlanabilir olup olmadığına bakmaz."""
    found = _find(text)
    return None if found is None else found[0]


def read_resize(text: str) -> ImageSize | None:
    """Mesaj var olan görselin yalnızca boyutunu değiştirmek istiyorsa o boyut."""
    found = _find(text)
    if found is None:
        return None
    size, match = found
    rest = f"{text[: match.start()]} {text[match.end() :]}"
    # Python büyük İ ve I harflerini Türkçe'ye göre küçültmez.
    words = re.findall(r"\w+", rest.replace("İ", "i").replace("I", "ı").lower())
    return size if all(_RESIZE_WORD.fullmatch(word) for word in words) else None


def _find(text: str) -> tuple[ImageSize, re.Match[str]] | None:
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
        return size, found
    return None


def with_typed_size(options: ImageOptions, text: str) -> ImageOptions:
    """Metinde boyut yazıyorsa onunla ve ona en yakın oranla, yazmıyorsa ayarın kendisi."""
    size = read_size(text)
    if size is None:
        return options
    return _nearest(options, size, tuple(RATIOS))


def with_common_aspect(options: ImageOptions) -> ImageOptions | None:
    """Modelde geniş ya da uzun oran yoksa denenecek ayar. Oran zaten her modelde varsa None."""
    if options.size is None or options.aspect in COMMON_ASPECTS:
        return None
    return _nearest(options, options.size, COMMON_ASPECTS)


def _nearest(
    options: ImageOptions, size: ImageSize, aspects: tuple[ImageAspect, ...]
) -> ImageOptions:
    aspect = max(aspects, key=lambda name: _kept(size, RATIOS[name]))
    return with_size(replace(options, aspect=aspect), size)


def with_size(options: ImageOptions, size: ImageSize) -> ImageOptions:
    """Aynı orandaki görsel, bu boyutta. Hazırlanamıyorsa UnsupportedImageSizeError verir."""
    sides = (size.width, size.height)
    is_too_far = _kept(size, RATIOS[options.aspect]) < MIN_KEPT
    if min(sides) < MIN_SIDE or max(sides) > MAX_SIDE or is_too_far:
        raise UnsupportedImageSizeError
    return replace(options, size=size)


def crop_note(options: ImageOptions) -> str:
    """Görsel istemine eklenen not. Üretilen görsel kırpılmayacaksa boştur."""
    if options.size is None:
        return ""
    kept = _kept(options.size, RATIOS[options.aspect])
    if kept > KEPT_WITHOUT_NOTE:
        return ""
    is_wider = options.size.width / options.size.height > RATIOS[options.aspect]
    edges = "üst ve alt" if is_wider else "sol ve sağ"
    empty = min(MAX_EMPTY, round((1 - kept) * 50) + EXTRA_EMPTY)
    return (
        f"\n\nÖnemli: Görselin {edges} kenarları sonradan kesilecek. Bu iki kenarın her birinde en"
        f" az %{empty} boş arka plan bırak. Çizimin ana konusunu bu boşluklara taşmayacak kadar"
        " küçük çiz ve ortala. Boşluğu çizgi ya da çerçeveyle gösterme."
    )


def _kept(size: ImageSize, ratio: float) -> float:
    """Bu orandaki görselden size'ın oranı kırpılınca kalan kısım, 0 ile 1 arasında."""
    change = size.width / size.height / ratio
    return min(change, 1 / change)


def _number(digits: str) -> int:
    return int(digits.replace(".", ""))
