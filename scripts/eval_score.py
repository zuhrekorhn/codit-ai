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
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Any

from eval_run import RESULTS, SETS, dollars, load_questions, read_lines
from model_service.domain.eval_scoring import Score, score

# Pahalı seçeneğin kazanması için gereken fark (docs/ROADMAP.md). Sınavdan önce yazıldı.
# Soru sayısı farklı bir set kendi okuma farkını set.json'da read_margin ile söyler.
SCORED_MARGIN = 11
READ_MARGIN = 12

Params = Mapping[str, Any]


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
