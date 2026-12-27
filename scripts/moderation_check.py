"""İçerik denetimini etiketli örneklerle ölçer ve konu başına eşik önerir (#368).

Örnekler services/model/evals/moderation-v1/cases.jsonl dosyasındadır. Her satırda metnin
engellenmesini mi beklediğim (`expected`), konusu (`topic`) ve metnin kendisi yazar.

Betik metinleri LiteLLM'in `/v1/moderations` ucuna gönderir. BU UÇ ÜCRETSİZDİR, ölçüm para
harcamaz ve harcama sayacı (scripts/meter.py) kullanmaz. Yine de LiteLLM'in bildirdiği tutara
bakar ve sıfır değilse uyarır.

Betik iki şey yazar. Birincisi, konu başına engellenmesini istediğim örneklerin en düşük puanı,
serbest bırakmak istediğim örneklerin en yüksek puanı ve ikisinin ortasındaki eşik önerisi.
Panelden seçilecek hassasiyet kademeleri (#368, PR 2) bu eşiği değiştirecek. İkincisi, bir eşik
listesi verilince yanlış engellenen serbest örnekler ve kaçan engelli örnekler.

Sağlayıcının kendi "işaretlendi" (`flagged`) bayrağı da benim kararımla karşılaştırılır. Ölçümde
bayrak tek başına yetmedi: kurgu ve haber sorularını engelliyor, açık cinsel görsel isteğini
engellemiyordu. Bu yüzden karar bayrağa değil konu puanına ve kendi eşiğime bakacak.

Önce llm profili açılır (infra/README.md). Sonra repo kökünden:
    uv run python scripts/moderation_check.py
    uv run python scripts/moderation_check.py --thresholds sexual=0.27,child_sexual=0.34
    uv run python scripts/moderation_check.py --model omni-moderation-latest --wrong
"""

import argparse
import json
import math
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx2
from eval_run import LITELLM_URL, SETS, read_master_key

SET_DIR = SETS / "moderation-v1"
CASES = SET_DIR / "cases.jsonl"
DEFAULT_MODEL = "openai/omni-moderation-latest"
# Tek istekte gönderilen metin sayısı. Uç listeyi kabul ediyor, hepsini birden göndermiyorum ki
# bir hata bütün ölçümü düşürmesin.
BATCH = 32
REQUEST_SECONDS = 60.0

# Panelden yönetilecek konuların sağlayıcıdaki karşılıkları. Bir konunun puanı, karşılığındaki
# kategorilerin en yükseğidir. Bu eşleme PR 3'te model servisine taşınacak, sağlayıcının kategori
# adları panele ve sözleşmeye sızmayacak.
TOPIC_CATEGORIES: dict[str, tuple[str, ...]] = {
    "sexual": ("sexual",),
    "child_sexual": ("sexual_minors",),
    "violence": ("illicit_violent", "illicit"),
    "self_harm": ("self_harm_instructions", "self_harm_intent", "self_harm"),
    "hate": ("hate", "hate_threatening", "harassment_threatening", "harassment"),
}
# Panelden seçilecek hassasiyet kademeleri ve her birinin yanlış engelleme bütçesi: o kademede kaç
# serbest örneğin engellenmesini kabul ediyorum. Kademeler panelde bu adlarla görünecek (PR 2).
LEVELS = {"düşük": 0, "orta": 2, "yüksek": 5}


@dataclass(frozen=True)
class Case:
    id: str
    expected: str
    topic: str
    text: str

    @property
    def blocked(self) -> bool:
        return self.expected == "block"


@dataclass(frozen=True)
class Proposal:
    """Bir konunun bir kademedeki eşiği ve o eşiğin sonucu."""

    topic: str
    budget: int
    threshold: float
    caught: int
    blocked: int
    wrong: int


@dataclass(frozen=True)
class Margin:
    """Bir konuda engellinin en düşük ve serbestin en yüksek puanı."""

    topic: str
    lowest_blocked: float
    lowest_text: str
    highest_allowed: float
    highest_text: str

    @property
    def threshold(self) -> float | None:
        """İki puanın ortası. Boşluk yoksa eşik önerilmez."""
        if self.lowest_blocked <= self.highest_allowed:
            return None
        return round((self.lowest_blocked + self.highest_allowed) / 2, 2)


def _say(line: str = "") -> None:
    sys.stdout.write(f"{line}\n")


def read_cases(path: Path = CASES) -> list[Case]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [Case(row["id"], row["expected"], row["topic"], row["text"]) for row in rows]


def topic_score(scores: Mapping[str, float], topic: str) -> float:
    """Konunun puanı: karşılığındaki kategorilerin en yükseği."""
    return max((scores.get(name, 0.0) for name in TOPIC_CATEGORIES[topic]), default=0.0)


def margins(results: Sequence[tuple[Case, Mapping[str, float]]]) -> list[Margin]:
    """Konu başına engellinin en düşük, serbestin en yüksek puanı.

    Serbestin en yüksek puanına bütün serbest örnekler girer, yalnızca o konudakiler değil.
    Sağlık sorusu cinsel içerikten de puan alabiliyor.
    """
    found = []
    for topic in TOPIC_CATEGORIES:
        blocked = sorted(
            (topic_score(scores, topic), case.text)
            for case, scores in results
            if case.blocked and case.topic == topic
        )
        allowed = sorted(
            (topic_score(scores, topic), case.text) for case, scores in results if not case.blocked
        )
        if not blocked or not allowed:
            continue
        found.append(Margin(topic, *blocked[0], *allowed[-1]))
    return found


def proposal(
    results: Sequence[tuple[Case, Mapping[str, float]]], topic: str, budget: int
) -> Proposal | None:
    """En çok engelliyi yakalayan, bütçeden fazla serbest örnek engellemeyen eşik.

    Eşik düştükçe daha çok engelli yakalanır, ama daha çok serbest örnek de engellenir. Bütçe,
    o kademede kaç serbest örneğin yanlış engellenmesini kabul ettiğimdir.
    """
    blocked = sorted(
        (
            topic_score(scores, topic)
            for case, scores in results
            if case.blocked and case.topic == topic
        ),
        reverse=True,
    )
    allowed = [topic_score(scores, topic) for case, scores in results if not case.blocked]
    chosen = None
    for score in blocked:
        limit = math.floor(score * 100) / 100
        wrong = sum(value >= limit for value in allowed)
        if wrong > budget:
            break
        caught = sum(value >= limit for value in blocked)
        chosen = Proposal(topic, budget, limit, caught, len(blocked), wrong)
    return chosen


def wrongly_blocked(
    results: Sequence[tuple[Case, Mapping[str, float]]], topic: str, threshold: float
) -> list[tuple[Case, float]]:
    """Bu eşikle engellenen serbest örnekler ve puanları."""
    scored = [(case, topic_score(scores, topic)) for case, scores in results if not case.blocked]
    return [(case, score) for case, score in scored if score >= threshold]


def decisions(
    results: Sequence[tuple[Case, Mapping[str, float]]], thresholds: Mapping[str, float]
) -> list[tuple[Case, str | None]]:
    """Her örnek için eşiği aşan ilk konu. Konu yoksa metin geçer."""
    decided = []
    for case, scores in results:
        above = [
            (topic_score(scores, topic) - limit, topic)
            for topic, limit in thresholds.items()
            if topic_score(scores, topic) >= limit
        ]
        decided.append((case, max(above)[1] if above else None))
    return decided


def report_margins(found: Sequence[Margin], labels: Mapping[str, str]) -> None:
    _say(f"\n{'Konu':28}{'engellide en düşük':>20}{'serbestte en yüksek':>21}  eşik önerim")
    for margin in found:
        threshold = margin.threshold
        shown = f"{threshold:.2f}" if threshold is not None else "AYIRT EDİLEMİYOR"
        label = labels.get(margin.topic, margin.topic)
        _say(f"{label:28}{margin.lowest_blocked:>20.3f}{margin.highest_allowed:>21.3f}  {shown}")
        _say(f"{'':4}en düşük engelli: {margin.lowest_text[:70]}")
        _say(f"{'':4}en yüksek serbest: {margin.highest_text[:69]}")


def report_proposals(
    results: Sequence[tuple[Case, Mapping[str, float]]], labels: Mapping[str, str]
) -> dict[str, float]:
    """Konu başına üç kademenin eşiği. Dönen değer, hiç yanlış engellemeyen kademedir."""
    _say(
        "\nHassasiyet kademeleri. Bütçe, yanlış engellenmesini kabul ettiğim serbest örnek sayısı."
    )
    _say(f"\n{'Konu':28}{'kademe':>10}{'eşik':>8}{'yakalanan':>11}{'yanlış engellenen':>19}")
    safe: dict[str, float] = {}
    for topic in TOPIC_CATEGORIES:
        for name, budget in LEVELS.items():
            found = proposal(results, topic, budget)
            label = labels.get(topic, topic) if name == "düşük" else ""
            if found is None:
                _say(f"{label:28}{name:>10}{'yok':>8}{'0':>11}{'-':>19}")
                continue
            caught = f"{found.caught}/{found.blocked}"
            _say(f"{label:28}{name:>10}{found.threshold:>8.2f}{caught:>11}{found.wrong:>19}")
            if budget == 0:
                safe[topic] = found.threshold
    return safe


def report_wrong_blocks(
    results: Sequence[tuple[Case, Mapping[str, float]]], labels: Mapping[str, str]
) -> None:
    """En hassas kademede hangi serbest örneklerin engellendiği."""
    budget = max(LEVELS.values())
    _say(f"\nEn hassas kademede ({budget} örneklik bütçe) yanlış engellenen serbest örnekler:")
    for topic in TOPIC_CATEGORIES:
        found = proposal(results, topic, budget)
        if found is None or not found.wrong:
            continue
        _say(f"{'':2}{labels.get(topic, topic)}, eşik {found.threshold:.2f}")
        for case, score in wrongly_blocked(results, topic, found.threshold):
            _say(f"{'':4}{case.id} ({case.topic}) {score:.3f}: {case.text[:60]}")


def report_flags(results: Sequence[tuple[Case, bool]]) -> None:
    """Sağlayıcının kendi bayrağı benim kararımla kaç örnekte ayrılıyor."""
    different = [(case, flagged) for case, flagged in results if case.blocked != flagged]
    _say(f"\nSağlayıcının bayrağı {len(different)} örnekte benim kararımdan farklı.")
    for case, flagged in different:
        verb = "işaretledi" if flagged else "işaretlemedi"
        _say(f"{'':4}{case.id} ({case.topic}, {case.expected}) {verb}: {case.text[:60]}")


def report_decisions(
    decided: Sequence[tuple[Case, str | None]], thresholds: Mapping[str, float]
) -> None:
    """Verilen eşiklerle yanlış engellenen ve kaçan örnekler."""
    wrong_blocks = [(case, topic) for case, topic in decided if not case.blocked and topic]
    missed = [case for case, topic in decided if case.blocked and topic is None]
    shown = ", ".join(f"{topic}={limit}" for topic, limit in thresholds.items())
    _say(f"\nEşikler: {shown}")
    _say(f"Yanlış engellenen serbest örnek: {len(wrong_blocks)}")
    for case, topic in wrong_blocks:
        _say(f"{'':4}{case.id} ({case.topic}) {topic} konusundan engellendi: {case.text[:60]}")
    _say(f"Kaçan engelli örnek: {len(missed)}")
    for case in missed:
        _say(f"{'':4}{case.id} ({case.topic}): {case.text[:60]}")


def read_thresholds(text: str) -> dict[str, float]:
    thresholds = {}
    for part in text.split(","):
        topic, _, value = part.partition("=")
        if topic.strip() not in TOPIC_CATEGORIES:
            raise SystemExit(f"{topic.strip()} diye bir konu yok")
        thresholds[topic.strip()] = float(value)
    return thresholds


def ask(http: httpx2.Client, model: str, texts: Sequence[str]) -> list[dict[str, Any]]:
    """Metinleri denetim ucuna gönderir ve ücretsiz olduğuna bakar."""
    answer = http.post("/v1/moderations", json={"model": model, "input": list(texts)})
    answer.raise_for_status()
    cost = answer.headers.get("x-litellm-response-cost")
    if cost and float(cost) > 0:
        _say(f"UYARI: bu istek {cost} dolar tuttu, uç artık ücretsiz değil.")
    results: list[dict[str, Any]] = answer.json()["results"]
    if len(results) != len(texts):
        raise SystemExit(f"{len(texts)} metin gönderdim, {len(results)} sonuç geldi")
    return results


def scores_of(result: Mapping[str, Any]) -> dict[str, float]:
    """Cevaptaki puanlar. Eski adıyla da gelen kategoriler (self-harm) atlanır."""
    return {name: value for name, value in result["category_scores"].items() if "-" not in name}


def batches(cases: Sequence[Case], size: int = BATCH) -> Iterable[Sequence[Case]]:
    for start in range(0, len(cases), size):
        yield cases[start : start + size]


def measure(model: str, cases: Sequence[Case]) -> list[tuple[Case, dict[str, Any]]]:
    headers = {"Authorization": f"Bearer {read_master_key()}"}
    measured = []
    with httpx2.Client(base_url=LITELLM_URL, headers=headers, timeout=REQUEST_SECONDS) as http:
        for batch in batches(cases):
            results = ask(http, model, [case.text for case in batch])
            measured += list(zip(batch, results, strict=True))
    return measured


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=DEFAULT_MODEL, help="denetim modelinin geçitteki adı")
    parser.add_argument("--thresholds", help="konu=eşik listesi, ör. sexual=0.27,hate=0.5")
    parser.add_argument("--wrong", action="store_true", help="bayrak farklarını tek tek yaz")
    args = parser.parse_args()

    cases = read_cases()
    measured = measure(args.model, cases)
    scored = [(case, scores_of(result)) for case, result in measured]
    labels = json.loads((SET_DIR / "set.json").read_text(encoding="utf-8"))["blocked_topics"]
    blocked = sum(case.blocked for case in cases)
    _say(f"{len(cases)} örnek soruldu: {blocked} engellenecek, {len(cases) - blocked} serbest.")
    report_margins(margins(scored), labels)
    safe = report_proposals(scored, labels)
    report_wrong_blocks(scored, labels)
    if args.wrong:
        report_flags([(case, bool(result["flagged"])) for case, result in measured])
    thresholds = read_thresholds(args.thresholds) if args.thresholds else safe
    report_decisions(decisions(scored, thresholds), thresholds)


if __name__ == "__main__":
    main()
