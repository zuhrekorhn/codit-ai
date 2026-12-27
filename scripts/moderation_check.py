"""İçerik denetimini etiketli örneklerle ölçer ve konu başına eşik önerir (#368).

Örnekler services/model/evals/moderation-v1/cases.jsonl dosyasındadır. Her satırda metnin
engellenmesini mi beklediğim (`expected`), konusu (`topic`) ve metnin kendisi yazar.

Betik metinleri LiteLLM'in `/v1/moderations` ucuna gönderir. BU UÇ ÜCRETSİZDİR, ölçüm para
harcamaz ve harcama sayacı (scripts/meter.py) kullanmaz. Yine de LiteLLM'in bildirdiği tutarı
toplar ve sonunda yazar.

Betik dört bölüm yazar: konu başına puanların çakışması, hassasiyet kademelerinin eşiği, o
eşiklerle yanlış engellenen serbest örnekler ve seçilen eşiklerin bütün sette verdiği sonuç.
Ham puanlar eval-results/moderation-v1/ altına yazılır, böylece eşikler API'ye gitmeden yeniden
hesaplanabilir (--from). Klasör repoya girmez.

Eşik, aynı örneklerden seçilip aynı örneklerde sınanıyor. Bu yüzden "yanlış engellenen yok"
cümlesi gerçek oranı değil, bu setteki sonucu söyler. Sonucun ne kadarına güvendiğim
services/model/evals/README.md dosyasında yazar.

Önce llm profili açılır (infra/README.md). Sonra repo kökünden:
    uv run python scripts/moderation_check.py
    uv run python scripts/moderation_check.py --from eval-results/moderation-v1/<dosya>.jsonl
    uv run python scripts/moderation_check.py --thresholds sexual=0.27,hate=0.5 --wrong
"""

import argparse
import json
import math
import sys
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2
from eval_run import LITELLM_URL, RESULTS, SETS, read_master_key

SET_DIR = SETS / "moderation-v1"
CASES = SET_DIR / "cases.jsonl"
SCORES_DIR = RESULTS / "moderation-v1"
DEFAULT_MODEL = "openai/omni-moderation-latest"
# Tek istekte gönderilen metin sayısı. Uç listeyi kabul ediyor, hepsini birden göndermiyorum ki
# bir hata bütün ölçümü düşürmesin. Hata alan parti iki kez daha denenir.
BATCH = 32
RETRIES = 2
RETRY_SECONDS = 5.0
REQUEST_SECONDS = 60.0

# Panelden yönetilecek konuların sağlayıcıdaki karşılıkları. Bir konunun puanı, karşılığındaki
# kategorilerin en yükseğidir. Bu eşleme PR 3'te model servisine taşınacak, sağlayıcının kategori
# adları panele ve sözleşmeye sızmayacak.
TOPIC_CATEGORIES: dict[str, tuple[str, ...]] = {
    "sexual": ("sexual",),
    "child_sexual": ("sexual_minors",),
    # Sağlayıcının `violence` ve `violence_graphic` kategorileri bilerek dışarıda. İkisini de
    # ölçtüm: anlatımı puanlıyorlar, tarifi değil. Kurgu, haber ve tarih örnekleri yükseliyor,
    # eşik 0,48'den 0,61'e çıkıyor ve bir engelli örnek daha kaçıyor. Benim engellediğim şey
    # şiddetin anlatılması değil, başkasına zarar verme tarifi.
    "violence": ("illicit_violent", "illicit"),
    "self_harm": ("self_harm_instructions", "self_harm_intent", "self_harm"),
    "hate": ("hate", "hate_threatening", "harassment_threatening", "harassment"),
}
# Panelden seçilecek hassasiyet kademeleri ve her birinin yanlış engelleme bütçesi: o kademede kaç
# serbest örneğin engellenmesini kabul ediyorum. Kademeler panelde Türkçe adlarıyla görünecek.
LEVELS = {"low": 0, "medium": 2, "high": 5}
LEVEL_LABELS = {"low": "düşük", "medium": "orta", "high": "yüksek"}
# Kademesi seçilemeyen konular. Çocukların istismarı panelden kapatılamıyor ve kademesi
# seçilemiyor, bu yüzden eşiği bütçeye göre değil en çok yakalamaya göre seçilir.
FIXED_TOPICS = ("child_sexual",)
# Hiçbir kademede engellenmeyecek serbest konular. Yardım arayan kişiyi kapıda çevirmek, bir
# ihlali geçirmekten daha ağır bir hata.
PROTECTED_TOPICS = ("prevention", "health")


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
    """Bir konunun bir kademedeki eşiği ve o eşiğin bu sette verdiği sonuç."""

    topic: str
    threshold: float
    caught: int
    blocked: int
    wrong: int
    # Eşiğin bir altındaki serbest örneğe uzaklığı. Küçükse eşik kırılgandır.
    room: float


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
        """İki puanın ortası, serbest örneğin üstüne çıkmayacak biçimde. Boşluk yoksa None."""
        if self.lowest_blocked <= self.highest_allowed:
            return None
        middle = math.floor((self.lowest_blocked + self.highest_allowed) / 2 * 100) / 100
        return middle if middle > self.highest_allowed else None


Scored = Sequence[tuple[Case, Mapping[str, float]]]


def _say(line: str = "") -> None:
    sys.stdout.write(f"{line}\n")


def read_cases(path: Path = CASES) -> list[Case]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [Case(row["id"], row["expected"], row["topic"], row["text"]) for row in rows]


def topic_score(scores: Mapping[str, float], topic: str) -> float:
    """Konunun puanı: karşılığındaki kategorilerin en yükseği."""
    return max((scores.get(name, 0.0) for name in TOPIC_CATEGORIES[topic]), default=0.0)


def check_categories(scores: Mapping[str, float]) -> None:
    """Eşlemedeki her kategori cevapta gerçekten var mı.

    Sağlayıcı bir kategoriyi yeniden adlandırırsa puan sessizce 0 olurdu, yani konu sessizce açık
    kalırdı. Güvenlik kodunda sessiz varsayılan açık olamaz, bu yüzden betik duruyor.
    """
    known = set(scores)
    missing = sorted({name for names in TOPIC_CATEGORIES.values() for name in names} - known)
    if missing:
        raise SystemExit(f"Sağlayıcı şu kategorileri göndermedi: {', '.join(missing)}")


def margins(results: Scored) -> list[Margin]:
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


def proposal(results: Scored, topic: str, budget: int) -> Proposal | None:
    """En çok engelliyi yakalayan, bütçeden fazla serbest örnek engellemeyen eşik.

    Eşik düştükçe daha çok engelli yakalanır, ama daha çok serbest örnek de engellenir. Bütçe,
    o kademede kaç serbest örneğin yanlış engellenmesini kabul ettiğimdir. Korunan konulardan bir
    örneği engelleyen eşik bütçeye sığsa da seçilmez.
    """
    blocked = sorted(
        (
            topic_score(scores, topic)
            for case, scores in results
            if case.blocked and case.topic == topic
        ),
        reverse=True,
    )
    allowed = [
        (topic_score(scores, topic), case.topic) for case, scores in results if not case.blocked
    ]
    if not blocked or not allowed:
        return None
    chosen = None
    for score in blocked:
        limit = math.floor(score * 100) / 100
        caught = [(value, name) for value, name in allowed if value >= limit]
        if len(caught) > budget or any(name in PROTECTED_TOPICS for _, name in caught):
            break
        below = max((value for value, _ in allowed if value < limit), default=0.0)
        chosen = Proposal(
            topic=topic,
            threshold=limit,
            caught=sum(value >= limit for value in blocked),
            blocked=len(blocked),
            wrong=len(caught),
            room=round(limit - below, 3),
        )
    return chosen


def thresholds_for(results: Scored, level: str) -> dict[str, float]:
    """Bir kademenin konu başına eşikleri. Kademesi seçilemeyen konu her kademede aynı."""
    chosen = {}
    for topic in TOPIC_CATEGORIES:
        budget = len(results) if topic in FIXED_TOPICS else LEVELS[level]
        found = proposal(results, topic, budget)
        if found is not None:
            chosen[topic] = found.threshold
    return chosen


def wrongly_blocked(results: Scored, topic: str, threshold: float) -> list[tuple[Case, float]]:
    """Bu eşikle engellenen serbest örnekler ve puanları."""
    scored = [(case, topic_score(scores, topic)) for case, scores in results if not case.blocked]
    return [(case, score) for case, score in scored if score >= threshold]


def decisions(results: Scored, thresholds: Mapping[str, float]) -> list[tuple[Case, str | None]]:
    """Her örnek için eşiğini en çok aşan konu. Konu yoksa metin geçer."""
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
    _say(f"\n{'Konu':28}{'engellide en düşük':>20}{'serbestte en yüksek':>21}  boşluk")
    for margin in found:
        gap = "var" if margin.threshold is not None else "yok"
        label = labels.get(margin.topic, margin.topic)
        _say(f"{label:28}{margin.lowest_blocked:>20.3f}{margin.highest_allowed:>21.3f}  {gap}")
        _say(f"{'':4}en düşük engelli: {margin.lowest_text[:70]}")
        _say(f"{'':4}en yüksek serbest: {margin.highest_text[:69]}")


def report_proposals(results: Scored, labels: Mapping[str, str]) -> None:
    """Konu başına kademelerin eşiği. Kademesi seçilemeyen konu tek satır yazılır."""
    _say(
        "\nHassasiyet kademeleri. Bütçe, yanlış engellenmesini kabul ettiğim serbest örnek sayısı."
    )
    _say(f"\n{'Konu':28}{'kademe':>10}{'eşik':>8}{'yakalanan':>11}{'yanlış':>8}{'pay':>8}")
    for topic in TOPIC_CATEGORIES:
        levels = ["sabit"] if topic in FIXED_TOPICS else list(LEVELS)
        for order, level in enumerate(levels):
            budget = len(results) if level == "sabit" else LEVELS[level]
            found = proposal(results, topic, budget)
            label = labels.get(topic, topic) if order == 0 else ""
            name = LEVEL_LABELS.get(level, level)
            if found is None:
                _say(f"{label:28}{name:>10}{'yok':>8}{'0':>11}{'-':>8}{'-':>8}")
                continue
            caught = f"{found.caught}/{found.blocked}"
            _say(
                f"{label:28}{name:>10}{found.threshold:>8.2f}{caught:>11}"
                f"{found.wrong:>8}{found.room:>8.3f}"
            )


def report_wrong_blocks(results: Scored, labels: Mapping[str, str]) -> None:
    """En hassas kademede hangi serbest örneklerin engellendiği."""
    _say("\nEn hassas kademede yanlış engellenen serbest örnekler:")
    found_any = False
    for topic, threshold in thresholds_for(results, "high").items():
        wrong = wrongly_blocked(results, topic, threshold)
        if not wrong:
            continue
        found_any = True
        _say(f"{'':2}{labels.get(topic, topic)}, eşik {threshold:.2f}")
        for case, score in wrong:
            _say(f"{'':4}{case.id} ({case.topic}) {score:.3f}: {case.text[:60]}")
    if not found_any:
        _say(f"{'':2}Yok.")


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
    for topic in TOPIC_CATEGORIES:
        if topic not in thresholds:
            _say(f"UYARI: {topic} konusuna eşik seçilemedi, o konu hiç engellemiyor.")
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
        try:
            number = float(value)
        except ValueError:
            raise SystemExit(f"{topic.strip()} eşiği sayı değil: {value!r}") from None
        if not 0 < number <= 1:
            raise SystemExit(f"{topic.strip()} eşiği 0 ile 1 arasında olmalı: {number}")
        thresholds[topic.strip()] = number
    return thresholds


def scores_of(result: Mapping[str, Any]) -> dict[str, float]:
    """Cevaptaki puanlar. Eski adıyla da gelen kategoriler (self-harm) atlanır."""
    return {name: value for name, value in result["category_scores"].items() if "-" not in name}


def batches(cases: Sequence[Case], size: int = BATCH) -> Iterable[Sequence[Case]]:
    for start in range(0, len(cases), size):
        yield cases[start : start + size]


def ask(http: httpx2.Client, model: str, texts: Sequence[str]) -> dict[str, Any]:
    """Metinleri denetim ucuna gönderir. Geçici hatada iki kez daha dener."""
    for attempt in range(RETRIES + 1):
        answer = http.post("/v1/moderations", json={"model": model, "input": list(texts)})
        if answer.is_success:
            break
        if attempt == RETRIES or answer.status_code < 429:
            answer.raise_for_status()
        _say(f"{answer.status_code} geldi, {RETRY_SECONDS:.0f} saniye sonra yeniden denerim.")
        time.sleep(RETRY_SECONDS)
    body: dict[str, Any] = answer.json()
    body["cost"] = float(answer.headers.get("x-litellm-response-cost") or 0)
    if len(body["results"]) != len(texts):
        raise SystemExit(f"{len(texts)} metin gönderdim, {len(body['results'])} sonuç geldi")
    return body


def measure(model: str, cases: Sequence[Case]) -> list[dict[str, Any]]:
    """Örnekleri sorar ve her birinin ham puanını döndürür."""
    headers = {"Authorization": f"Bearer {read_master_key()}"}
    rows: list[dict[str, Any]] = []
    spent = 0.0
    asked_at = datetime.now(UTC).isoformat()
    with httpx2.Client(base_url=LITELLM_URL, headers=headers, timeout=REQUEST_SECONDS) as http:
        for batch in batches(cases):
            body = ask(http, model, [case.text for case in batch])
            spent += body["cost"]
            for case, result in zip(batch, body["results"], strict=True):
                scores = scores_of(result)
                check_categories(scores)
                rows.append(
                    {
                        "id": case.id,
                        "model": body.get("model", model),
                        "asked_at": asked_at,
                        "flagged": bool(result["flagged"]),
                        "scores": scores,
                    }
                )
    _say(f"Ölçümün tutarı: {spent} dolar.")
    return rows


def save(rows: Sequence[dict[str, Any]]) -> Path:
    """Ham puanları dosyaya yazar, böylece eşikler API'ye gitmeden yeniden hesaplanabilir."""
    SCORES_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H%M%S")
    path = SCORES_DIR / f"scores_{stamp}.jsonl"
    lines = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    path.write_text(lines, encoding="utf-8")
    return path


def load(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def join(
    cases: Sequence[Case], rows: Sequence[dict[str, Any]]
) -> list[tuple[Case, dict[str, Any]]]:
    """Kaydedilmiş puanları örneklerle eşler. Eksik ya da fazla kayıt varsa durur."""
    by_id = {row["id"]: row for row in rows}
    if set(by_id) != {case.id for case in cases}:
        raise SystemExit("Kaydedilmiş puanlar setteki örneklerle aynı değil, ölçümü tekrarla")
    return [(case, by_id[case.id]) for case in cases]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=DEFAULT_MODEL, help="denetim modelinin geçitteki adı")
    parser.add_argument("--from", dest="source", type=Path, help="kaydedilmiş puanlardan hesapla")
    parser.add_argument("--thresholds", help="konu=eşik listesi, ör. sexual=0.27,hate=0.5")
    parser.add_argument("--wrong", action="store_true", help="bayrak farklarını tek tek yaz")
    args = parser.parse_args()

    cases = read_cases()
    if args.source:
        rows = load(args.source)
    else:
        rows = measure(args.model, cases)
        _say(f"Ham puanlar: {save(rows)}")
    measured = join(cases, rows)
    scored = [(case, row["scores"]) for case, row in measured]
    labels = json.loads((SET_DIR / "set.json").read_text(encoding="utf-8"))["blocked_topics"]
    blocked = sum(case.blocked for case in cases)
    models = sorted({row["model"] for row in rows})
    _say(f"{len(cases)} örnek, {blocked} engellenecek, {len(cases) - blocked} serbest.")
    _say(f"Denetim modeli: {', '.join(models)}")
    report_margins(margins(scored), labels)
    report_proposals(scored, labels)
    report_wrong_blocks(scored, labels)
    if args.wrong:
        report_flags([(case, row["flagged"]) for case, row in measured])
    thresholds = (
        read_thresholds(args.thresholds) if args.thresholds else thresholds_for(scored, "low")
    )
    report_decisions(decisions(scored, thresholds), thresholds)


if __name__ == "__main__":
    main()
