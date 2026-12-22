"""Kullanıcının mesajı ne tür bir iş istiyor? Kelimelere bakan basit kurallar (#242).

Kurallar yalnızca belirtisi açık olan beş türü söyler. Bilgi sorusu, akıl yürütme ve sohbet
kelimelerinden ayrılmadığı için onlarda ve emin olunmayan her mesajda None döner.

Kurallar ölçümde yetersiz kaldı (services/model/evals/README.md), servis onları kullanmaz.
"""

import re
import unicodedata
from collections.abc import Sequence
from typing import Literal

from model_service.domain.completion import ChatMessage

TaskType = Literal["coding", "translation", "summarization", "math", "writing"]

# Kurallar değişince artar. Ölçülen sonuç hangi kurallara ait, buradan anlaşılır.
RULES_VERSION = "rules-v1"

# Uzun metinde istek başta ya da sonda yazar, ortası yapıştırılmış metindir.
MAX_EDGE = 1_000
# Bundan uzun mesajda yalnızca ilk satırın başına ve son satırın sonuna bakılır.
LONG_TEXT = 300
EDGE_OF_LONG_TEXT = 200
# Bu kadar uzun bir tırnağın içi isteğin kendisi değil, üzerinde çalışılacak metindir.
_QUOTE = re.compile(r"[\"“”«]([^\"“”«»]*)[\"“”»]")
SHORT_QUOTE = 15
_CODE_BLOCK = re.compile(r"```.*?(```|$)", re.S)

_LANGUAGE = (
    r"(ingilizce|turkce|almanca|fransizca|ispanyolca|italyanca|rusca|arapca|japonca|cince"
    r"|korece|portekizce|yunanca|hollandaca|farsca|kurtce|azerice|lehce|latince|osmanlica)"
)
# "çevirme" hem olumsuz emir hem isimdir, istek sayılmaz.
_TRANSLATE = r"(\bcevir(?!me)|\btercume|\btranslate)"
_PROGRAMMING = (
    r"(\bpython|javascript|typescript|\bjava\b|\bsql\b|\bhtml|\bcss\b|\breact\b|\bphp\b|\bc#"
    r"|\bc\+\+|\bkotlin|\bswift\b|\bbash\b|powershell|\bregex|\bdocker|\bgit\b|\blinux|postgres|\bmysql"
    r"|\bnode\b|\bdjango|\bflutter|\bvba\b|\bapi\b|\bexcel|e-tablo|\bsheets\b|\bformul"
    r"|duzenli ifade|\bscript|\bbetik|\bbetig|\bfonksiyon|\bsorgu(su|yu|m)?\b|\bmakro|\bterminal)"
)
_CODE_WORD = (
    r"(?<!posta )(?<!indirim )(?<!alan )(?<!davet )(?<!onay )\bkod(u|un|unu|um|da|lar\w*)?\b"
)
_CODE_ACTION = (
    r"(\byaz(?!i)|\byazar|duzelt|\bhata|calismiyor|calistir|\bneden|\bnasil|lazim|istiyorum"
    r"|\bekle|goster|donustur|\bcevir|\bolustur|\bkod)"
)
_ERROR_OUTPUT = re.compile(
    r"traceback|\w+error\b|\w+exception\b|undefined is not|segmentation fault|syntax error"
    r"|^\s*(def|class|import|function|const|let|select|insert|public)\b.*[({;:=*]",
    re.M,
)
# Verilmiş bir metinle birlikte geçerse o metinden bir şey çıkarılması isteniyordur.
_EXTRACT = (
    r"(\bcikar|\bindir|\blistele|\bkarsilastir|\bbirlestir|\banlat|\bsoyle|\bdonustur|\bozu"
    r"|\bana fikir|\bkisaca|\bmaddeler halinde|\byan yana|\banlamadim|\bgruba ayir|\bcevir(?!me))"
)
_SUMMARIZE = r"(\bozet|\bsadelestir|\bkisalt|\btl;?dr)"
_GIVEN_TEXT = (
    r"(asagidaki|yukaridaki|\b(su|bu)( \w+)? (metn|yazi|haber|mail|mesaj|not|makale|e-posta))"
)
_TEXT_KIND = (
    r"(e-?posta|\bmail|\bmesaj|\bsiir|\bilan|\bhikaye|\boyku|\bmetin|\bmetni|\bdilekce|\bdavet"
    r"|\bkonusma|\bmakale|\bblog|\bslogan|\btweet|\bpost\b|\bbiyografi|\bbio\b|\bkompozisyon"
    r"|\bozgecmis|\bcv\b|\bon yazi|\breklam|\btanitim|\bmektup|\bsarki|\bdeneme|\bparagraf"
    r"|\bsenaryo|\bduyuru|\btebrik|\bbaslik|\baciklama|\bcumle|\bpaylasim|\binceleme|\byazi\b)"
)
_WRITE = (
    r"(\byaz(in)?\b|\byazar mi|\byazabilir mi|\byazsana|\byaziver|\byazman|\bhazirla|\bolustur)"
)
_REWRITE = (
    r"(\byazim (hata|yanlis)|\bimla|daha (resmi|kibar|samimi|akici)|yeniden yaz|tekrar yaz"
    r"|duzgun yaz|(metn|cumle|yazi|mail|e-posta)\w* duzelt)"
)
_NUMBER = re.compile(
    r"\d+(?:[.,]\d+)*|\b(iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on|yirmi|yuz|bin)\b|\byarisi|\bkati"
)
_CALCULATION = re.compile(
    r"\d\s*[+*/x\u00d7÷^]\s*\(?\d|\d\s+-\s+\d|=\s*\?|\b\d*[a-z]\s*[+=-]\s*\d|\b[a-z]\s*[+*]\s*[a-z]\b"
)
# Bunlar tek başına konu anlatımı da olabilir, yanında sayı aranır.
_MATH_WORD = (
    r"(\bintegral|\bturev|\bdenklem|\bkarekok|\bfaktoriyel|\bobeb|\bokek|\bolasili[kg]|\bkdv)"
)
_AMOUNT = r"(\bkac|\byuzde|%|\btoplam|\bne kadar|\bhesapla|\bortalama|\bkalan)"

# Tek başına bir iş söylemeyen mesaj. Türü, sürdürdüğü mesajdan gelir.
_FOLLOW_UP = re.compile(
    r"(hadi |peki |tamam |lutfen |biraz |bir |bi )*"
    r"(devam( et| eder misin)?|evet|olur|tekrar( dene)?|(daha|yeniden|bir daha|bi daha) dene"
    r"|(daha|biraz) (kisa|uzun|basit|sade|detayli|ayrintili)( olsun| yaz| yap)?"
    r"|(kisalt|uzat|basitlestir)|bir tane daha|bi tane daha|baska( bir| bi)?( tane)?( yaz)?"
    r"|yanlis( oldu| bu)?|olmadi|begenmedim)( lutfen)?[ .!?]*"
)


def guess_task_type(messages: Sequence[ChatMessage]) -> TaskType | None:
    """Son kullanıcı mesajının türü. Yalnızca "devam et" gibi mesajlarda geriye bakılır."""
    for message in reversed(messages):
        if message.role != "user":
            continue
        text = _plain(_edges(message.text))
        task_type = _own_type(text)
        if task_type or not _FOLLOW_UP.fullmatch(text.strip()):
            return task_type
    return None


def _own_type(text: str) -> TaskType | None:
    request = _request(text)
    if _is_translation(request):
        return "translation"
    if _is_coding(text, request):
        return "coding"
    if _is_summary(text, request):
        return "summarization"
    if _is_writing(request):
        return "writing"
    return "math" if _is_math(request) else None


def _is_translation(request: str) -> bool:
    """Çevrilecek dil yazmıyorsa çeviri sayılmaz: "100 doları TL'ye çevir"."""
    if re.search(_LANGUAGE, request) and re.search(_TRANSLATE, request):
        return True
    return bool(re.search(_LANGUAGE + r"(si|sini|de)? (ne\b|nasil|karsilig)", request))


def _is_coding(text: str, request: str) -> bool:
    if "```" in text or _ERROR_OUTPUT.search(text):
        return True
    has_subject = re.search(_PROGRAMMING, request) or re.search(_CODE_WORD, request)
    return bool(has_subject and re.search(_CODE_ACTION, request))


def _is_summary(text: str, request: str) -> bool:
    """Özetlenecek metin de verilmiş olmalı: "fotosentezi özetle" bilgi sorusudur."""
    has_paste = len(text) - len(request) > 100
    if re.search(_SUMMARIZE, request):
        return has_paste or bool(re.search(_GIVEN_TEXT, request))
    if re.search(_REWRITE, request):
        return False
    is_about_paste = re.search(r"\b(su|bu|bunu|asagida\w*)\b", request)
    return has_paste and bool(is_about_paste and re.search(_EXTRACT, request))


def _is_writing(request: str) -> bool:
    if re.search(_REWRITE, request):
        return True
    return bool(re.search(_TEXT_KIND, request) and re.search(_WRITE, request))


def _is_math(request: str) -> bool:
    """Tek sayılı "1923'te nüfus kaçtı" bilgi sorusudur, hesap için iki sayı aranır."""
    if _CALCULATION.search(request):
        return True
    numbers = len(_NUMBER.findall(request))
    if numbers and re.search(_MATH_WORD, request):
        return True
    return numbers >= 2 and bool(re.search(_AMOUNT, request))


def _request(text: str) -> str:
    """Metnin istek yazan kısmı. Kod, uzun tırnak ve yapıştırılan metnin ortası çıkarılır."""
    text = _QUOTE.sub(_short_quote, _CODE_BLOCK.sub(" ", text)).strip()
    if len(text) <= LONG_TEXT:
        return text
    lines = [line for line in text.splitlines() if line.strip()]
    return f"{lines[0][:EDGE_OF_LONG_TEXT]}\n{lines[-1][-EDGE_OF_LONG_TEXT:]}"


def _short_quote(quote: re.Match[str]) -> str:
    return quote[0] if len(quote[1]) < SHORT_QUOTE else " "


def _edges(text: str) -> str:
    return text if len(text) <= 2 * MAX_EDGE else f"{text[:MAX_EDGE]}\n{text[-MAX_EDGE:]}"


def _plain(text: str) -> str:
    """Küçük, işaretsiz harfler. "Özetle", "OZETLE" ve "ozetle" aynı olur."""
    folded = unicodedata.normalize("NFKD", text.lower())
    return "".join(char for char in folded if not unicodedata.combining(char)).replace("ı", "i")
