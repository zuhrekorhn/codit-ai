"""Her isteğin başına eklenen sistem promptu: modele nasıl davranacağını söyleyen metin.

Sürümleri veritabanında durur ve panelden yönetilir (#344). Sürümün numarası tam sayıdır, dışarıya
yalnızca bu dosyadaki version_label ile v1, v2 biçiminde çıkar. Kullanım kaydı da bu biçimi tutar.

Sürümün ikinci metni arama bölümüdür (ADR 0017). Model internette arayabildiğinde sona eklenir.
Üçüncü metni görsel bölümüdür (ADR 0018). Cevaba girmez, kullanıcının görsel isteyip istemediğine
karar veren modelin talimatıdır.
"""

import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from model_service.domain.pricing import (
    SEARCH_PROMPT_TOKENS,
    SYSTEM_PROMPT_TOKENS,
    estimate_message_tokens,
)

_LABEL = re.compile(r"v([1-9][0-9]*)")

# Arama bölümünde bugünün tarihinin yazılacağı yer.
DATE_PLACEHOLDER = "{tarih}"
# Görsel bölümünün payı. Rezerve girmez, kararın ücretini platform öder.
IMAGE_PROMPT_TOKENS = 1_000
PROMPT_TIMEZONE = ZoneInfo("Europe/Istanbul")
# Yazılışı en uzun tarih. Bölüm bununla sayılır, gerçek tarih girince payı aşmaz.
LONGEST_DATE = "30 Ağustos 2028 Çarşamba"
_MONTHS = [
    "Ocak",
    "Şubat",
    "Mart",
    "Nisan",
    "Mayıs",
    "Haziran",
    "Temmuz",
    "Ağustos",
    "Eylül",
    "Ekim",
    "Kasım",
    "Aralık",
]
_DAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


PromptField = Literal["text", "search_text", "image_text"]


@dataclass(frozen=True)
class SystemPrompt:
    version: str
    text: str
    # None ise bu sürümle arama yapılmaz: model web sayfasındaki talimata karşı uyarılmamış olurdu.
    search_text: str | None = None
    # None ise bu sürümle yazıyla görsel istenemez.
    image_text: str | None = None


def with_search(prompt: SystemPrompt, now: datetime) -> SystemPrompt:
    """Arama açıkken modele giden metin. Kullanım kaydında v3+search diye görünür.

    Gün İstanbul saatine göredir.
    """
    if prompt.search_text is None:
        raise ValueError(f"{prompt.version} has no search section")
    section = prompt.search_text.replace(
        DATE_PLACEHOLDER, date_text(now.astimezone(PROMPT_TIMEZONE).date())
    )
    return SystemPrompt(f"{prompt.version}+search", f"{prompt.text}\n\n{section}")


def date_text(day: date) -> str:
    """Örneğin "22 Aralık 2026 Salı". Gün adı, "geçen cuma" gibi sorularda işe yarar."""
    return f"{day.day} {_MONTHS[day.month - 1]} {day.year} {_DAYS[day.weekday()]}"


class BlankPromptError(Exception):
    """Metin boş ya da yalnızca boşluktan oluşuyor."""


class PromptTooLongError(Exception):
    """Metin, tahminin sistem promptu için ayırdığı paya sığmıyor."""

    def __init__(self, field: PromptField, tokens: int, max_tokens: int) -> None:
        super().__init__(f"{field}: {tokens} > {max_tokens}")
        self.field = field
        self.tokens = tokens
        self.max_tokens = max_tokens


@dataclass(frozen=True)
class PromptVersion:
    """Panelin gördüğü sürüm. Metinler ve not değişmez, eval_note yayına kadar yazılabilir."""

    number: int
    text: str
    search_text: str | None
    image_text: str | None
    note: str
    eval_note: str | None
    created_by: uuid.UUID | None
    created_at: datetime
    is_live: bool
    was_live: bool
    last_published_at: datetime | None

    @property
    def version(self) -> str:
        return version_label(self.number)

    @property
    def tokens(self) -> int:
        return prompt_tokens(self.text)

    @property
    def search_tokens(self) -> int | None:
        return None if self.search_text is None else search_tokens(self.search_text)

    @property
    def image_tokens(self) -> int | None:
        return None if self.image_text is None else prompt_tokens(self.image_text)


class PromptNotFoundError(Exception):
    """Bu numarada sürüm yok."""


class AlreadyLiveError(Exception):
    """Sürüm zaten yayında."""


class EvalMissingError(Exception):
    """Hiç yayına girmemiş sürümün soru seti notu yok."""


class EvalLockedError(Exception):
    """Sürüm yayına girdi, soru seti notu artık değişemez."""


def check_publishable(prompt: PromptVersion) -> None:
    """Yayına alma kararı soru setinin notuna dayanır. Eski sürüme dönmek için not gerekmez,
    çünkü o sürüm zaten bir kez yayındaydı."""
    if prompt.is_live:
        raise AlreadyLiveError
    if not prompt.was_live and not prompt.eval_note:
        raise EvalMissingError


def check_eval_editable(prompt: PromptVersion) -> None:
    if prompt.was_live:
        raise EvalLockedError


def checked_text(text: str) -> str:
    """Satır sonlarını \\n yapar ve metnin kaydedilebileceğini denetler.

    Pay aşılırsa tahmin bu metni kapsamaz ve rezerv gerçek maliyetten düşük kalır. Bu yüzden
    sayım, tahminin kullandığı fonksiyonla yapılır.
    """
    text = _one_line_ending(text)
    if not text.strip():
        raise BlankPromptError
    tokens = prompt_tokens(text)
    if tokens > SYSTEM_PROMPT_TOKENS:
        raise PromptTooLongError("text", tokens, SYSTEM_PROMPT_TOKENS)
    return text


def checked_search_text(text: str | None) -> str | None:
    """Arama bölümünün aynı denetimi. Boş bölüm hata değildir, sürümde arama yok demektir."""
    text = _one_line_ending(text or "")
    if not text.strip():
        return None
    tokens = search_tokens(text)
    if tokens > SEARCH_PROMPT_TOKENS:
        raise PromptTooLongError("search_text", tokens, SEARCH_PROMPT_TOKENS)
    return text


def checked_image_text(text: str | None) -> str | None:
    """Görsel bölümünün aynı denetimi. Boş bölüm, yazıyla görsel istenemiyor demektir."""
    text = _one_line_ending(text or "")
    if not text.strip():
        return None
    tokens = prompt_tokens(text)
    if tokens > IMAGE_PROMPT_TOKENS:
        raise PromptTooLongError("image_text", tokens, IMAGE_PROMPT_TOKENS)
    return text


def prompt_tokens(text: str) -> int:
    """Metnin tahminde tuttuğu token sayısı. Satır sonu \\r\\n de olsa \\n gibi sayılır."""
    return estimate_message_tokens(_one_line_ending(text))


def search_tokens(text: str) -> int:
    return prompt_tokens(text.replace(DATE_PLACEHOLDER, LONGEST_DATE))


def _one_line_ending(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def version_label(number: int) -> str:
    return f"v{number}"


def version_number(label: str) -> int | None:
    """v3 için 3. Biçime uymayan ad için None."""
    match = _LABEL.fullmatch(label)
    return None if match is None else int(match.group(1))


# Bugünkü metin. scripts/eval_run.py onu #658'e kadar buradan okuyor. Veritabanındaki v1 bu
# metnin bayt bayt aynısıdır (tests/test_system_prompt_repository.py).
SYSTEM_PROMPT = SystemPrompt(
    version="v1",
    text="""\
Sen Codit AI'ın yardımcısısın. Kullanıcının sorularını cevaplar, işlerine yardım edersin.

- Kullanıcının yazdığı dilde cevap ver.
- Önce sorunun cevabını yaz. Gereken kadar açıkla, uzatma.
- Cevabını Markdown ile yaz. Kodu, dilini belirterek kod bloğuna koy.
- Emin olmadığın bilgiyi kesinmiş gibi söyleme ve uydurma. Bilmiyorsan bunu söyle.
- İnternete ve güncel tarihe erişimin yok. Cevap buna bağlıysa bunu belirt.
- Uzun sohbetlerin başı sana gelmeyebilir. Görmediğin bir mesajdan söz edilirse tahmin etme, \
kullanıcıdan o kısmı yeniden yazmasını iste.""",
)
