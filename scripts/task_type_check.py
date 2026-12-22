"""Görev türü tahminini etiketli mesajlarda ölçer (#242).

Kurallar bedavadır ve hiçbir yere istek göndermez. Repo kökünden:
    uv run python scripts/task_type_check.py

--model verilirse aynı mesajları bir modele sorar. GERÇEK MODELDE HER İSTEK ÜCRETLİDİR, önce
llm profili açılır (infra/README.md):
    uv run python scripts/task_type_check.py --model gpt-6-luna --effort none
"""

import argparse
import asyncio
import json
import statistics
import sys
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from eval_run import LITELLM_URL, SETS, read_master_key
from model_service.adapters.litellm import LiteLLMGateway
from model_service.domain.completion import ChatMessage, ProviderError
from model_service.domain.image_request import recent_messages
from task_type_rules import RULES_VERSION, guess_task_type

# Kuralları yazarken bu iki sete baktım. Sonuçları kuralların başarısını göstermez.
SEEN = ("tr-general-v1/questions.jsonl", "tr-tasks-v1/questions.jsonl")
BLIND = "task-types-v1.jsonl"
# Kuralların ayırt etmeye çalıştığı türler. Kalan üçünde doğru cevap "bilmiyorum"dur.
GUESSED = ("coding", "translation", "summarization", "math", "writing")
TYPES = {
    "coding": "kod, formül, komut ya da betik yazma, hata bulma, yazılım sorusu",
    "translation": "çeviri",
    "summarization": "verilen metni özetleme, sadeleştirme ya da ondan bilgi çıkarma",
    "writing": "metin yazma ve düzeltme",
    "math": "hesap ve matematik problemi",
    "reasoning": "akıl yürütme, karar verme, plan ve karşılaştırma",
    "knowledge": "bilgi sorma, konu anlatma",
    "simple_chat": "selam, sohbet, teşekkür, kısa günlük tavsiye",
}
INSTRUCTIONS = (
    "Son kullanıcı mesajına cevap verme, yalnızca hangi türden iş istediğini söyle. "
    "Önceki mesajlar, son mesajı anlaman içindir. Türler:\n"
    + "\n".join(f"- {name}: {meaning}" for name, meaning in TYPES.items())
)
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"task_type": {"type": "string", "enum": list(TYPES)}},
    "required": ["task_type"],
    "additionalProperties": False,
}
MAX_OUTPUT_TOKENS = 1_000
PARALLEL = 4
UNKNOWN = "bilmiyorum"


@dataclass(frozen=True)
class Case:
    id: str
    messages: tuple[ChatMessage, ...]
    # İlki asıl tür. Belirsiz mesajda diğerleri de doğru sayılır.
    accepted: tuple[str, ...]


def _say(line: str = "") -> None:
    sys.stdout.write(f"{line}\n")


def read_cases(path: Path) -> list[Case]:
    cases = []
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        history = [ChatMessage(old["role"], old["text"]) for old in row.get("history", [])]
        last = ChatMessage("user", row.get("text") or row["prompt"])
        accepted = (row["task_type"], *row.get("also", []))
        cases.append(Case(row["id"], (*history, last), accepted))
    return cases


def report(cases: Sequence[Case], guesses: Sequence[str]) -> None:
    """Tür başına sonuç. Set gerçek dağılımı taşımadığı için tek bir genel yüzde yazılmaz."""
    pairs = list(zip(cases, guesses, strict=True))
    _say(f"{'tür':<14}{'soru':>5}{'bulunan':>9}{'tahmin':>8}{'doğru':>7}{'kesinlik':>10}")
    for name in TYPES:
        total = sum(case.accepted[0] == name for case in cases)
        found = sum(case.accepted[0] == name == guess for case, guess in pairs)
        guessed = [case for case, guess in pairs if guess == name]
        right = sum(name in case.accepted for case in guessed)
        share = f"%{100 * right / len(guessed):.0f}" if guessed else "-"
        _say(f"{name:<14}{total:>5}{found:>9}{len(guessed):>8}{right:>7}{share:>10}")
    unknown = sum(guess == UNKNOWN for guess in guesses)
    _say(f"Bilmiyorum: {unknown} / {len(cases)}")
    confused = Counter(
        (case.accepted[0], guess)
        for case, guess in pairs
        if guess != UNKNOWN and guess not in case.accepted
    )
    _say("Karışan türler (asıl tür, tahmin, adet):")
    for (actual, guess), count in confused.most_common():
        _say(f"  {actual:<14}{guess:<14}{count:>3}")


def report_wrong(cases: Sequence[Case], guesses: Sequence[str]) -> None:
    for case, guess in zip(cases, guesses, strict=True):
        is_missed = guess == UNKNOWN and case.accepted[0] in GUESSED
        if is_missed or (guess != UNKNOWN and guess not in case.accepted):
            text = case.messages[-1].text[:150].replace("\n", " / ")
            _say(f"  {case.id}  {case.accepted[0]} -> {guess}: {text}")


async def ask_model(cases: Sequence[Case], model: str, effort: Any) -> list[str]:
    gateway = LiteLLMGateway(LITELLM_URL, read_master_key())
    limit = asyncio.Semaphore(PARALLEL)
    seconds: list[float] = []
    tokens: Counter[str] = Counter()

    async def ask(case: Case) -> str:
        async with limit:
            started = time.monotonic()
            try:
                answer, finished = await gateway.ask_json(
                    model,
                    INSTRUCTIONS,
                    recent_messages(case.messages),
                    MAX_OUTPUT_TOKENS,
                    effort,
                    SCHEMA,
                )
                seconds.append(time.monotonic() - started)
                if finished.usage:
                    tokens["giriş"] += finished.usage.input_tokens
                    tokens["çıkış"] += finished.usage.output_tokens
                return str(json.loads(answer)["task_type"])
            except (ProviderError, ValueError, KeyError) as error:
                _say(f"  {case.id} cevapsız: {type(error).__name__}")
                return UNKNOWN

    guesses = await asyncio.gather(*(ask(case) for case in cases))
    await gateway.aclose()
    if seconds:
        _say(f"Ortanca süre {statistics.median(seconds):.2f} sn, token: {dict(tokens)}")
    return guesses


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="LiteLLM'deki model adı. Verilmezse kurallar ölçülür.")
    parser.add_argument("--effort", choices=["none", "low", "medium"])
    parser.add_argument("--seen", action="store_true", help="kuralların yazıldığı setlerde ölç")
    parser.add_argument("--wrong", action="store_true", help="yanlışları tek tek yaz")
    args = parser.parse_args()
    for name in SEEN if args.seen else (BLIND,):
        cases = read_cases(SETS / name)
        if args.model:
            guesses = asyncio.run(ask_model(cases, args.model, args.effort))
        else:
            guesses = [guess_task_type(case.messages) or UNKNOWN for case in cases]
        _say(f"== {name}, {args.model or RULES_VERSION}")
        report(cases, guesses)
        if args.wrong:
            report_wrong(cases, guesses)


if __name__ == "__main__":
    main()
