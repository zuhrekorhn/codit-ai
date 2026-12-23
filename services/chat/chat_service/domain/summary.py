"""Uzun sohbetin eski bölümünün yerine giden özet (ADR 0020).

Bütün sınırlar bu dosyadadır. Boylar token değil bayttır, ölçümde 3,3 bayt 1 token etti.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from chat_service.domain.content import Content
from chat_service.domain.history import (
    AttachedImage,
    HistoryMessage,
    Turn,
    build_history,
    current_answer,
    past_messages,
    without_images,
)

# Modele gidecek sohbet bunu aşınca hazır özetler kullanılmaya başlar (yaklaşık 144.000 token).
USE_AT_BYTES = 475_000
# model her mesaja metninin yanında 10 token, yani 20 bayt sayar. Burada sayılmasaydı çok kısa
# mesajlı sohbette model eski mesajları özet devreye girmeden atardı.
MESSAGE_BYTES = 20
# model ekli görseli 3.000 token, yani 6.000 bayt sayar (ADR 0021).
IMAGE_BYTES = 6_000
# Özetler bundan sonra sessizce hazırlanır. model en eski mesajları, web araması açıkken bu hesapla
# yaklaşık 494 KB'ta atmaya başlıyor. Sınırda hazırlansaydı araya giren uzun mesaj onları attırırdı.
PREPARE_AT_BYTES = 365_000
# Sohbetin aynen giden son bölümü (yaklaşık 20.000 token).
RECENT_BYTES = 66_000
# Tek seferde özetlenen bölüm (yaklaşık 10.000 token). Tek bir sıra bundan uzunsa bölünmez.
SECTION_BYTES = 33_000
# Bir seferde çıkacak en fazla özet. Kalanı sonraki mesajda çıkar.
MAX_SECTIONS = 12
# Modele giden özetlerin ve aynen giden metinlerin ayrı ayrı sınırı. Aşılırsa en eskisi gitmez.
SUMMARY_BYTES = 130_000
VERBATIM_BYTES = 130_000
# Kullanıcının 1.000 token'dan uzun mesajı ve en az 10 satırlık kod özetten geri getirilemez,
# özetin yanında aynen gider.
LONG_TEXT_BYTES = 3_300
LONG_CODE_LINES = 10

_CODE = re.compile(r"```.*?```", re.DOTALL)
_NEXT_SECTION = "\n\n--- Sonraki bölüm ---\n"


@dataclass(frozen=True)
class SummarySection:
    """Sohbetin from_seq ile to_seq arasındaki sıralarının özeti. Son sıra hiç özetlenmez."""

    from_seq: int
    to_seq: int
    text: str
    # Önceden hazırlanan özet, sohbet dolana kadar kullanılmaz ve kullanıcıya gösterilmez.
    is_active: bool


@dataclass(frozen=True)
class Section:
    """Özetlenecek bölüm."""

    from_seq: int
    to_seq: int
    messages: tuple[HistoryMessage, ...]


@dataclass(frozen=True)
class Prompt:
    """Modele gidecek sohbet: eski bölümün özeti ve ondan sonraki mesajlar."""

    messages: tuple[HistoryMessage, ...]
    summary: str | None = None
    # Hazır bekleyen özetler ilk kez kullanıldıysa sonuncusunun son sırası.
    activates_to: int | None = None


def build_prompt(
    turns: Sequence[Turn],
    question: Content,
    sections: Sequence[SummarySection],
    attached: tuple[AttachedImage, ...] = (),
) -> Prompt:
    """sections eskiden yeniye ve aralıksızdır. turns sohbetin birinci sırasından başlar."""
    active = [section for section in sections if section.is_active]
    prompt = _prompt(turns, question, active, attached)
    if len(active) == len(sections) or _size(prompt) <= USE_AT_BYTES:
        return prompt
    ready = _prompt(turns, question, sections, attached)
    return Prompt(ready.messages, ready.summary, activates_to=sections[-1].to_seq)


def may_need_summary(turns: Sequence[Turn]) -> bool:
    """Veritabanına bakmadan önceki ucuz soru: sohbetin tamamı bile kısaysa özet gerekmez."""
    return _turns_size(turns) >= PREPARE_AT_BYTES


def is_full(turns: Sequence[Turn], sections: Sequence[SummarySection]) -> bool:
    """Sohbet kullanılan özetlerle bile dolu mu? Doluysa çıkan özet beklemeden kullanılır."""
    active = [section for section in sections if section.is_active]
    start = active[-1].to_seq if active else 0
    summary = _summary(turns, active) if active else ""
    return _bytes(summary) + _turns_size(turns[start:]) >= USE_AT_BYTES


def sections_to_summarize(
    turns: Sequence[Turn], sections: Sequence[SummarySection], *, at_least: int | None = None
) -> list[Section]:
    """Hazır özetler kullanılsa da uzun kalan sohbetin özetlenecek bölümleri, eskiden yeniye.

    turns yeni soruyu içermez. Bir bölümü dolduramayan son sıralar özetlenmeden kalır. at_least
    verilmezse sınır PREPARE_AT_BYTES'tır.
    """
    start = sections[-1].to_seq if sections else 0
    summary = _summary(turns, sections) if sections else ""
    if _bytes(summary) + _turns_size(turns[start:]) < (
        PREPARE_AT_BYTES if at_least is None else at_least
    ):
        return []
    sizes = [_turns_size([turn]) for turn in turns]
    return [
        Section(first, last, tuple(without_images(past_messages(turns[first - 1 : last]))))
        for first, last in section_ranges(sizes, start)
    ]


def section_ranges(sizes: Sequence[int], summarized_to: int) -> list[tuple[int, int]]:
    """Özetlenecek bölümlerin ilk ve son sıraları. sizes her sıranın boyudur.

    Son sıra hep dışarıda kalır, cevabı yeniden üretilebilir.
    """
    end, recent = len(sizes), 0
    while end > summarized_to and recent < RECENT_BYTES:
        end -= 1
        recent += sizes[end]
    found: list[tuple[int, int]] = []
    first, size = summarized_to + 1, 0
    for seq in range(first, end + 1):
        size += sizes[seq - 1]
        if size >= SECTION_BYTES:
            found.append((first, seq))
            first, size = seq + 1, 0
    return found[:MAX_SECTIONS]


def _turns_size(turns: Sequence[Turn]) -> int:
    return _messages_size(past_messages(turns))


def _messages_size(messages: Sequence[HistoryMessage]) -> int:
    return sum(
        MESSAGE_BYTES + _bytes(_text(message.content)) + IMAGE_BYTES * len(message.attached)
        for message in messages
    )


def _prompt(
    turns: Sequence[Turn],
    question: Content,
    sections: Sequence[SummarySection],
    attached: tuple[AttachedImage, ...],
) -> Prompt:
    if not sections:
        return Prompt(tuple(build_history(turns, question, attached)))
    recent = turns[sections[-1].to_seq :]
    return Prompt(tuple(build_history(recent, question, attached)), _summary(turns, sections))


def _size(prompt: Prompt) -> int:
    return _bytes(prompt.summary or "") + _messages_size(prompt.messages)


def _summary(turns: Sequence[Turn], sections: Sequence[SummarySection]) -> str:
    """Bölümlerin özetleri, her birinin altında o bölümden aynen saklanan metinler."""
    summary_room, verbatim_room = SUMMARY_BYTES, VERBATIM_BYTES
    parts: list[str] = []
    for section in reversed(sections):
        summary_room -= _bytes(section.text)
        if summary_room < 0:
            break
        kept: list[str] = []
        for text in reversed(list(_long_texts(turns[section.from_seq - 1 : section.to_seq]))):
            if _bytes(text) <= verbatim_room:
                verbatim_room -= _bytes(text)
                kept.append(text)
        heading = ["## Aynen saklanan içerik"] if kept else []
        parts.append("\n\n".join([section.text, *heading, *reversed(kept)]))
    return _NEXT_SECTION.join(reversed(parts))


def _long_texts(turns: Sequence[Turn]) -> Iterator[str]:
    for turn in turns:
        question = _text(turn.question)
        if _bytes(question) > LONG_TEXT_BYTES:
            yield f"KULLANICININ GÖNDERDİĞİ METİN:\n{question}"
        else:
            yield from (f"KULLANICININ KODU:\n{code}" for code in _long_code(question))
        answer = current_answer(turn.answers)
        if answer is not None:
            written = _long_code(_text(answer.content))
            yield from (f"ASİSTANIN YAZDIĞI KOD:\n{code}" for code in written)


def _long_code(text: str) -> list[str]:
    return [code for code in _CODE.findall(text) if code.count("\n") > LONG_CODE_LINES]


def _text(content: Content) -> str:
    return "".join(part.text for part in content)


def _bytes(text: str) -> int:
    return len(text.encode())
