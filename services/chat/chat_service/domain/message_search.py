"""Mesajların içinde arama: mesajın aranan metni ve eşleşen yerin çevresi."""

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from chat_service.domain.content import Content
from chat_service.domain.title_search import plain

# Eşleşen yerden önce ve toplamda gösterilen karakter sayısı.
SNIPPET_BEFORE = 40
SNIPPET_LENGTH = 160

# Cevabın içindeki kaynaklar, "([site.com](adres))" (packages/markdown/src/citations.ts).
# Uzunluklar sınırlı, yoksa kapanmayan parantezlerle dolu bir metinde arama çok uzardı.
_CITATIONS = re.compile(
    r"(?<!\s)\s*\((?:[,;]?\s{0,9}\[[^\]]{0,300}\]\(https?:[^)\s]{0,2000}\))+\)",
)


@dataclass(frozen=True)
class SnippetPart:
    text: str
    is_match: bool


def searched_text(content: Content, *, is_answer: bool) -> str:
    """Kullanıcının ekranda gördüğü metin. Cevabın kaynak adresleri orada görünmez."""
    text = "\n\n".join(part.text for part in content)
    if not is_answer or "](http" not in text:
        return text
    return _CITATIONS.sub("", text)


def snippet(text: str, words: tuple[str, ...]) -> tuple[SnippetPart, ...]:
    """İlk eşleşmenin çevresi, eşleşen yerleri ayrı parçalar olarak. text bütün kelimeleri içerir.

    Konum yerine parça döner, çünkü tarayıcı emojiyi Python'dan farklı sayar.
    """
    text = " ".join(text.split())
    # Sadeleşince harf sayısı değişebilir. Her sade harfin asıl metindeki yeri tutulur.
    places = [place for place, char in enumerate(text) for _ in _plain_char(char)]
    plain_text = "".join(_plain_char(char) for char in text)
    first = min((plain_text.find(word), len(word)) for word in words)
    start, end = _window(text, places[first[0]], places[first[0] + first[1] - 1] + 1)
    marked = _marked(text, plain_text, places, words)

    parts: list[SnippetPart] = []
    for place in range(start, end):
        if parts and parts[-1].is_match == marked[place]:
            parts[-1] = SnippetPart(parts[-1].text + text[place], marked[place])
        else:
            parts.append(SnippetPart(text[place], marked[place]))
    before = [SnippetPart("…", is_match=False)] if start > 0 else []
    after = [SnippetPart("…", is_match=False)] if end < len(text) else []
    return (*before, *parts, *after)


@lru_cache(maxsize=4096)
def _plain_char(char: str) -> str:
    return plain(char)


def _window(text: str, match_start: int, match_end: int) -> tuple[int, int]:
    """Gösterilecek aralık. Kelime ortasından başlamaz ve bitmez, eşleşme hep içinde kalır."""
    start = max(0, match_start - SNIPPET_BEFORE)
    if start > 0:
        space = text.find(" ", start, match_start)
        start = match_start if space < 0 else space + 1
    end = min(len(text), max(start + SNIPPET_LENGTH, match_end))
    if end < len(text):
        space = text.rfind(" ", match_end, end + 1)
        end = end if space < 0 else space
    while end < len(text) and unicodedata.combining(text[end]):
        end += 1
    return start, end


def _marked(text: str, plain_text: str, places: list[int], words: tuple[str, ...]) -> list[bool]:
    marked = [False] * len(text)
    for word in set(words):
        found = plain_text.find(word)
        while found >= 0:
            last = places[found + len(word) - 1]
            # Harfin ardından gelen ayrı işaret de harfle birlikte boyanır.
            while last + 1 < len(text) and unicodedata.combining(text[last + 1]):
                last += 1
            for place in range(places[found], last + 1):
                marked[place] = True
            found = plain_text.find(word, found + len(word))
    return marked
