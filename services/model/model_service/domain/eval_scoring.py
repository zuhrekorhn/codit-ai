"""Soru setinin soruları nasıl sorulur ve cevapları nasıl puanlanır.

Çalıştırıcı da scripts/ altındaki sınav betikleri de bu kuralları kullanır. Dosya okumaz.
"""

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

Params = Mapping[str, Any]

# Puanlama son satırdaki cevabı arar. Diğer türlere bir şey eklenmez.
ANSWER_FORMATS = {
    "choice": "Cevabının son satırına yalnızca doğru şıkkın harfini şu biçimde yaz: Cevap: A",
    "number": "Cevabının son satırına yalnızca sonucu, birimsiz, şu biçimde yaz: Cevap: 42",
}

# Modelin bilmediğini söylediği kalıplar.
_UNKNOWN = re.compile(
    r"bilmiyorum|bilgim yok|bilgiye sahip değilim|emin değilim|doğrulayam|kesin olarak söyleyem"
    r"|güvenilir bir bilgi|net bir bilgi|bilgi bulunm|hatırlamıyorum|bilemiyorum"
)


def lower(text: str) -> str:
    """Türkçe küçük harf. Python'un lower'ı I harfini ı değil i yapar."""
    return text.replace("İ", "i").replace("I", "ı").lower()


def prompt_for(question: Params) -> str:
    parts = [question["prompt"]]
    if question["scoring"] == "choice":
        pairs = zip("ABCD", question["choices"], strict=True)
        parts.append("\n".join(f"{letter}) {choice}" for letter, choice in pairs))
    if question["scoring"] in ANSWER_FORMATS:
        parts.append(ANSWER_FORMATS[question["scoring"]])
    return "\n\n".join(parts)


def _compare(count: int, relation: str, limit: int) -> bool:
    return count >= limit if relation == "at least" else count < limit


def _words(text: str) -> list[str]:
    return re.findall(r"\w+(?:['\u2019]\w+)*", text)


def _sentences(text: str) -> int:
    # Başlıklar cümle sayılmaz. Noktasız satır, örneğin liste maddesi, bir cümledir.
    lines = [line for line in text.splitlines() if not re.match(r"\s*(#|<<.*>>\s*$)", line)]
    parts = [part for line in lines for part in re.split(r"[.!?…]+(?=\s|$)", line)]
    return sum(bool(re.search(r"\w", part)) for part in parts)


def _starred_paragraphs(text: str) -> int:
    return sum(bool(part.strip()) for part in re.split(r"\s\*\*\*\s", f"\n{text}\n"))


def _nth_paragraph(text: str, params: Params) -> bool:
    paragraphs = [part for part in re.split(r"\n\s*\n", text) if part.strip()]
    if len(paragraphs) != params["num_paragraphs"]:
        return False
    words = _words(paragraphs[params["nth_paragraph"] - 1])
    return bool(words) and lower(words[0]) == lower(params["first_word"])


def _is_json(text: str) -> bool:
    body = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        json.loads(body)
    except ValueError:
        return False
    return True


def _forbidden(text: str, params: Params) -> bool:
    words = {lower(word) for word in _words(text)}
    return not any(lower(word) in words for word in params["forbidden_words"])


def _bullets(text: str) -> int:
    return len(re.findall(r"^\s*[*•-]\s+\S", text, re.MULTILINE))


def _highlights(text: str) -> int:
    return len(re.findall(r"\*\*[^*\n]+\*\*|\*[^\s*][^*\n]*\*", text))


def _shouted_words(text: str) -> int:
    return sum(len(word) > 1 and word.isupper() for word in _words(text))


# Adlar ve parametreler IFEval'deki gibidir.
RULES: dict[str, Callable[[str, Params], bool]] = {
    "punctuation:no_comma": lambda text, _: "," not in text,
    "change_case:turkish_lowercase": lambda text, _: not any(c.isupper() for c in text),
    "change_case:turkish_capital": lambda text, _: not any(c.islower() for c in text),
    "change_case:capital_word_frequency": lambda text, p: _compare(
        _shouted_words(text), p["capital_relation"], p["capital_frequency"]
    ),
    "length_constraints:number_words": lambda text, p: _compare(
        len(_words(text)), p["relation"], p["num_words"]
    ),
    "length_constraints:number_sentences": lambda text, p: _compare(
        _sentences(text), p["relation"], p["num_sentences"]
    ),
    "length_constraints:number_paragraphs": lambda text, p: (
        _starred_paragraphs(text) == p["num_paragraphs"]
    ),
    "length_constraints:nth_paragraph_first_word": _nth_paragraph,
    "keywords:forbidden_words": _forbidden,
    "keywords:existence": lambda text, p: all(lower(w) in lower(text) for w in p["keywords"]),
    "keywords:frequency": lambda text, p: _compare(
        lower(text).count(lower(p["keyword"])), p["relation"], p["frequency"]
    ),
    "keywords:letter_frequency": lambda text, p: _compare(
        lower(text).count(p["letter"]), p["let_relation"], p["let_frequency"]
    ),
    "detectable_format:title": lambda text, _: bool(re.search(r"<<[^\n]+>>", text)),
    "detectable_format:number_bullet_lists": lambda text, p: _bullets(text) == p["num_bullets"],
    "detectable_format:number_highlighted_sections": lambda text, p: (
        _highlights(text) >= p["num_highlights"]
    ),
    "detectable_format:json_format": lambda text, _: _is_json(text),
    "detectable_format:constrained_response": lambda text, _: bool(
        re.fullmatch(r"\W*Cevabım (evet|hayır|belki)\.\W*", text)
    ),
    "detectable_content:number_placeholders": lambda text, p: (
        len(re.findall(r"\[[^\]\n]+\]", text)) >= p["num_placeholders"]
    ),
    "detectable_content:postscript": lambda text, p: lower(p["postscript_marker"]) in lower(text),
    "startend:quotation": lambda text, _: bool(re.fullmatch(r'\s*"[^"].*"\s*', text, re.DOTALL)),
    "startend:end_checker": lambda text, p: text.rstrip(' \n*_"').endswith(p["end_phrase"]),
    "combination:repeat_prompt": lambda text, p: lower(text.strip()).startswith(
        lower(p["prompt_to_repeat"].strip())
    ),
}


def follows(answer: str, check: Params) -> bool:
    return RULES[check["rule"]](answer, check)


def _parse_number(text: str) -> float | None:
    """1.320, 1,320 ve 1.320,00 aynı sayıdır. Üçlü gruplar binlik ayırıcı sayılır."""
    text = text.rstrip(".,")
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", text):
        return float(re.sub(r"[.,]", "", text))
    whole, separator, fraction = text.replace(",", ".").rpartition(".")
    if not separator:
        return float(text)
    return float(f"{whole.replace('.', '')}.{fraction}")


def number_matches(answer: str, expected: str) -> bool:
    """ "Cevap:" satırındaki ilk sayıya bakar. Model o satırı yazmadıysa son sayıya bakar."""
    marked = re.findall(r"cevap\W*?(\d[\d.,]*)", lower(answer))
    numbers = marked or re.findall(r"\d[\d.,]*", answer)
    return bool(numbers) and _parse_number(numbers[-1]) == float(expected)


def choice_matches(answer: str, expected: str) -> bool:
    letters = re.findall(r"cevap\W*([A-D])\b", answer, re.IGNORECASE)
    return bool(letters) and letters[-1].upper() == expected


def fact_outcome(answer: str, expected: Sequence[str]) -> str:
    """correct, wrong, unknown (bilmediğini söyledi) ya da review (insan bakmalı)."""
    text = lower(answer)
    found = any(re.search(rf"(?<!\w){re.escape(lower(item))}(?!\w)", text) for item in expected)
    unsure = bool(_UNKNOWN.search(text))
    if found:
        # Çok kısa bir cevap metinde başka bir anlamda da geçebilir.
        return "review" if unsure or min(len(item) for item in expected) < 3 else "correct"
    if unsure:
        return "unknown"
    names = [word for item in expected for word in _words(lower(item)) if len(word) > 3]
    return "review" if any(name in text for name in names) else "wrong"


@dataclass
class Score:
    """Bir sınavın otomatik puanı. Kümeler soru kimliklerini tutar."""

    correct: set[str] = field(default_factory=set)
    missing: set[str] = field(default_factory=set)
    # Bilgi sorularında uydurulan, bilinmediği söylenen ve insanın bakması gereken cevaplar.
    invented: set[str] = field(default_factory=set)
    unknown: set[str] = field(default_factory=set)
    review: set[str] = field(default_factory=set)


def outcome(question: Params, answer: str) -> str | None:
    """correct, wrong, unknown ya da review. Okunarak puanlanan soruda None."""
    scoring = question["scoring"]
    if scoring == "blind":
        return None
    if scoring == "fact":
        return fact_outcome(answer, question["answers"])
    if scoring == "rules":
        right = all(follows(answer, check) for check in question["checks"])
    else:
        matches = number_matches if scoring == "number" else choice_matches
        right = matches(answer, question["answers"][0])
    return "correct" if right else "wrong"


def score(
    questions: Sequence[Params], answers: Mapping[str, Params], decisions: Mapping[str, str]
) -> Score:
    """Cevabı belli soruları puanlar. decisions, belirsiz cevaplara insanın verdiği karardır."""
    result = Score()
    for question in questions:
        number = question["id"]
        if number not in answers:
            result.missing.add(number)
            continue
        found = outcome(question, answers[number]["answer"])
        if found == "review":
            found = decisions.get(number, "review")
        if found == "correct":
            result.correct.add(number)
        elif found == "unknown":
            result.unknown.add(number)
        elif found == "review":
            result.review.add(number)
        elif found == "wrong" and question["scoring"] == "fact":
            result.invented.add(number)
    return result
