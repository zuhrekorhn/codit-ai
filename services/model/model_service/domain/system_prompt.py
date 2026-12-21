"""Her isteğin başına eklenen sistem promptu: modele nasıl davranacağını söyleyen metin.

Sürümleri veritabanında durur ve panelden yönetilir (#344). Sürümün numarası tam sayıdır, dışarıya
yalnızca bu dosyadaki version_label ile v1, v2 biçiminde çıkar. Kullanım kaydı da bu biçimi tutar.
"""

import re
import uuid
from dataclasses import dataclass
from datetime import datetime

from model_service.domain.pricing import SYSTEM_PROMPT_TOKENS, estimate_message_tokens

_LABEL = re.compile(r"v([1-9][0-9]*)")


@dataclass(frozen=True)
class SystemPrompt:
    version: str
    text: str


class BlankPromptError(Exception):
    """Metin boş ya da yalnızca boşluktan oluşuyor."""


class PromptTooLongError(Exception):
    """Metin, tahminin sistem promptu için ayırdığı paya sığmıyor."""

    def __init__(self, tokens: int, max_tokens: int) -> None:
        super().__init__(f"{tokens} > {max_tokens}")
        self.tokens = tokens
        self.max_tokens = max_tokens


@dataclass(frozen=True)
class PromptVersion:
    """Panelin gördüğü sürüm. Metin ve not değişmez, eval_note yayına kadar yazılabilir."""

    number: int
    text: str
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
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise BlankPromptError
    tokens = prompt_tokens(text)
    if tokens > SYSTEM_PROMPT_TOKENS:
        raise PromptTooLongError(tokens, SYSTEM_PROMPT_TOKENS)
    return text


def prompt_tokens(text: str) -> int:
    """Metnin tahminde tuttuğu token sayısı. Satır sonu \\r\\n de olsa \\n gibi sayılır."""
    return estimate_message_tokens(text.replace("\r\n", "\n").replace("\r", "\n"))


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
