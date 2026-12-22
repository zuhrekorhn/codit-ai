"""Sınav cevaplarını puanlar ve iki ayarı kazanma kuralına göre karşılaştırır (#313).

Önce scripts/eval_run.py soruları sorar. Sonra repo kökünden:
    uv run python scripts/eval_score.py                                   # bütün sınavların tablosu
    uv run python scripts/eval_score.py gpt-6-luna_none gpt-6-luna_low    # ikisini karşılaştırır

Karşılaştırmada pahalı seçenek ikinci yazılır. Kazanma kuralı docs/ROADMAP.md'de.
Bu betik istek göndermez, para harcamaz.
"""

import argparse
import hashlib
import io
import json
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Any

from eval_run import RESULTS, SETS, dollars, load_questions, read_lines

# Pahalı seçeneğin kazanması için gereken fark (docs/ROADMAP.md). Sınavdan önce yazıldı.
# Soru sayısı farklı bir set kendi okuma farkını set.json'da read_margin ile söyler.
SCORED_MARGIN = 11
READ_MARGIN = 12

Params = Mapping[str, Any]

# Modelin bilmediğini söylediği kalıplar.
_UNKNOWN = re.compile(
    r"bilmiyorum|bilgim yok|bilgiye sahip değilim|emin değilim|doğrulayam|kesin olarak söyleyem"
    r"|güvenilir bir bilgi|net bir bilgi|bilgi bulunm|hatırlamıyorum|bilemiyorum"
)


def lower(text: str) -> str:
    """Türkçe küçük harf. Python'un lower'ı I harfini ı değil i yapar."""
    return text.replace("İ", "i").replace("I", "ı").lower()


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


def _is_correct(question: Params, answer: str) -> bool:
    if question["scoring"] == "rules":
        return all(follows(answer, check) for check in question["checks"])
    matches = number_matches if question["scoring"] == "number" else choice_matches
    return matches(answer, question["answers"][0])


def score(
    questions: Sequence[Params], answers: Mapping[str, Params], decisions: Mapping[str, str]
) -> Score:
    """Cevabı belli soruları puanlar. decisions, belirsiz cevaplara insanın verdiği karardır."""
    result = Score()
    for question in questions:
        number = question["id"]
        if number not in answers:
            result.missing.add(number)
        elif question["scoring"] == "fact":
            outcome = fact_outcome(answers[number]["answer"], question["answers"])
            if outcome == "review":
                outcome = decisions.get(number, "review")
            groups = {
                "correct": result.correct,
                "wrong": result.invented,
                "unknown": result.unknown,
                "review": result.review,
            }
            groups[outcome].add(number)
        elif question["scoring"] != "blind" and _is_correct(question, answers[number]["answer"]):
            result.correct.add(number)
    return result


@dataclass(frozen=True)
class Readings:
    """Okuma sayfasında verilen kararlar (scripts/eval_read.py)."""

    pairs: dict[str, dict[str, str]]
    facts: dict[str, dict[str, str]]


def load_readings(path: Path) -> Readings:
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return Readings(data.get("pairs", {}), data.get("facts", {}))


def second_is_left(pair: tuple[str, str], question_id: str) -> bool:
    """İkinci sınavın cevabı solda mı? Karışık görünür ama aynı soru için hep aynıdır."""
    digest = hashlib.sha256(f"{pair[0]}|{pair[1]}|{question_id}".encode()).digest()
    return digest[0] % 2 == 1


def count_votes(pair: tuple[str, str], votes: Mapping[str, str]) -> tuple[int, int, int]:
    """Birincinin kazandığı, ikincinin kazandığı ve eşit sayılan soru sayısı."""
    first = second = equal = 0
    for question_id, vote in votes.items():
        if vote == "equal":
            equal += 1
        elif (vote == "left") == second_is_left(pair, question_id):
            second += 1
        else:
            first += 1
    return first, second, equal


def read_margin(set_name: str) -> int:
    info = json.loads((SETS / set_name / "set.json").read_text(encoding="utf-8"))
    return int(info.get("read_margin", READ_MARGIN))


def expensive_wins(scored_gap: int, read_gap: int, margin: int = READ_MARGIN) -> bool:
    """Farklar pahalı seçeneğin lehine artıdır."""
    by_score = scored_gap >= SCORED_MARGIN and read_gap > -margin
    by_reading = read_gap >= margin and scored_gap > -SCORED_MARGIN
    return by_score or by_reading


def load_answers(folder: Path, run: str) -> dict[str, dict[str, Any]]:
    path = folder / f"{run}.jsonl"
    if not path.exists():
        raise SystemExit(f"{path} yok. Önce scripts/eval_run.py çalışmalı.")
    return {line["id"]: line for line in read_lines(path) if "error" not in line}


def describe(
    run: str, questions: Sequence[Params], answers: Mapping[str, Params], result: Score
) -> str:
    groups = {"rules": "kurala uyma", "number": "matematik", "choice": "genel bilgi"}
    groups |= {"fact": "bilgi sorusu"}
    parts = []
    for scoring, label in groups.items():
        ids = {question["id"] for question in questions if question["scoring"] == scoring}
        parts.append(f"{label} {len(result.correct & ids)}/{len(ids)}")
    lines = [f"{run}: {len(result.correct)} doğru ({', '.join(parts)})"]
    lines.append(f"  uydurma {len(result.invented)}, bilmediğini söyleme {len(result.unknown)}")
    if answers:
        first = [line["first_text_ms"] for line in answers.values() if line["first_text_ms"]]
        wait = f"{median(first) / 1000:.1f} sn" if first else "yok"
        cost = sum(line["cost"] for line in answers.values())
        lines.append(f"  ilk metne kadar ortanca süre {wait}, tutar {dollars(cost)}")
    if result.review:
        lines.append(f"  ELLE BAKILACAK: {', '.join(sorted(result.review))}")
    if result.missing:
        lines.append(f"  CEVAPSIZ: {len(result.missing)} soru, sonuç geçerli değil")
    return "\n".join(lines) + "\n"


def compare(
    pair: tuple[str, str],
    scores: Sequence[Score],
    readings: Readings,
    blind_count: int,
    margin: int,
) -> str:
    votes = readings.pairs.get("__".join(pair), {})
    first, second, equal = count_votes(pair, votes)
    scored_gap = len(scores[1].correct) - len(scores[0].correct)
    text = (
        f"\nBetiğin puanladığı sorularda fark: {scored_gap:+d}\n"
        f"Okunan sorular: {pair[0]} {first}, {pair[1]} {second}, eşit {equal}\n"
    )
    if len(votes) < blind_count or any(item.missing or item.review for item in scores):
        return text + "Karar için cevapsız, bakılacak ya da okunmamış soru kalmamalı.\n"
    winner = pair[1] if expensive_wins(scored_gap, second - first, margin) else pair[0]
    return text + f"Kurala göre seçilen: {winner}\n"


def main() -> None:
    # Windows'ta çıktı bir dosyaya ya da Git Bash'e giderken Türkçe harfler bozulmasın.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Sınav cevaplarını puanlar")
    parser.add_argument("runs", nargs="*", help="karşılaştırılacak iki sınav, pahalı olan ikinci")
    parser.add_argument("--set", default="tr-general-v1")
    args = parser.parse_args()
    if len(args.runs) not in (0, 2):
        parser.error("ya hiç sınav yazılmaz ya da iki sınav yazılır")
    folder = RESULTS / args.set
    questions = load_questions(args.set)
    readings = load_readings(folder / "readings.json")
    runs = args.runs or sorted(path.stem for path in folder.glob("*.jsonl"))
    scores = []
    for run in runs:
        answers = load_answers(folder, run)
        scores.append(score(questions, answers, readings.facts.get(run, {})))
        sys.stdout.write(describe(run, questions, answers, scores[-1]))
    if args.runs:
        blind_count = sum(question["scoring"] == "blind" for question in questions)
        margin = read_margin(args.set)
        sys.stdout.write(compare((runs[0], runs[1]), scores, readings, blind_count, margin))


if __name__ == "__main__":
    main()
