"""Uzun sohbetin eski bölümünün yerine giden özet (ADR 0020).

Bütün sınırlar bu dosyadadır. Boylar token değil bayttır, ölçümde 3,3 bayt 1 token etti.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from chat_service.domain.content import Content
from chat_service.domain.history import HistoryMessage, Turn, build_history, current_answer

# Modele gidecek sohbet bunu aşınca hazır özetler kullanılmaya başlar (yaklaşık 144.000 token).
USE_AT_BYTES = 475_000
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
class Prompt:
    """Modele gidecek sohbet: eski bölümün özeti ve ondan sonraki mesajlar."""

    messages: tuple[HistoryMessage, ...]
    summary: str | None = None
    # Hazır bekleyen özetler ilk kez kullanıldıysa sonuncusunun son sırası.
    activates_to: int | None = None


def build_prompt(
    turns: Sequence[Turn], question: Content, sections: Sequence[SummarySection]
) -> Prompt:
    """sections eskiden yeniye ve aralıksızdır. turns sohbetin birinci sırasından başlar."""
    active = [section for section in sections if section.is_active]
    prompt = _prompt(turns, question, active)
    if len(active) == len(sections) or _size(prompt) <= USE_AT_BYTES:
        return prompt
    ready = _prompt(turns, question, sections)
    return Prompt(ready.messages, ready.summary, activates_to=sections[-1].to_seq)


def _prompt(turns: Sequence[Turn], question: Content, sections: Sequence[SummarySection]) -> Prompt:
    if not sections:
        return Prompt(tuple(build_history(turns, question)))
    recent = turns[sections[-1].to_seq :]
    return Prompt(tuple(build_history(recent, question)), _summary(turns, sections))


def _size(prompt: Prompt) -> int:
    return _bytes(prompt.summary or "") + sum(_bytes(_text(m.content)) for m in prompt.messages)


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
