"""Görsel isteği kontrolünü etiketli cümlelerle dener (ADR 0018).

Cümleler services/model/evals/image-requests-v1.jsonl dosyasındadır. Her satırda mesajın görsel
isteyip istemediği, önceki konuşma ve tarifte geçmesi gereken kelimeler yazar. Betik servisin
kendi kodunu çalıştırır, istekler doğrudan LiteLLM'e gider. Harcaması panele yazılır
(scripts/meter.py).

GERÇEK MODELDE HER İSTEK ÜCRETLİDİR. GPT-6 Luna ile bütün set yaklaşık 0,01 dolar tutar.
Yönlendiricinin modeli ya da talimatı değişince yeniden çalıştırılır.

Önce llm profili açılır (infra/README.md). Sonra repo kökünden:
    uv run python scripts/image_request_check.py --model gpt-6-luna --effort low
"""

import argparse
import asyncio
import json
import re
import statistics
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from eval_run import LITELLM_URL, SETS, Target, load_prompt, load_target, read_master_key
from meter import Meter, request_row
from model_service.adapters.litellm import LiteLLMGateway
from model_service.application.route_message import TIME_LIMIT_SECONDS
from model_service.domain.completion import ProviderError
from model_service.domain.image_request import (
    ANSWER_SCHEMA,
    MAX_OUTPUT_TOKENS,
    UnreadableAnswerError,
    read_decision,
    recent_messages,
)
from model_service.domain.message import ChatMessage
from model_service.domain.pricing import estimate_input_tokens, worst_case_cost
from model_service.domain.selection import ReasoningEffort
from model_service.domain.task_type import TASK_SECTION
from model_service.domain.usage import usage_cost

SENTENCES = SETS / "image-requests-v1.jsonl"
PROMPT = SETS / "prompts" / "v7.md"
# Konuşmada görselin yerine geçen yazı (chat_service/domain/history.py, IMAGE_NOTE).
IMAGE_NOTE = "[Bu isteğe bir görsel oluşturuldu ve kullanıcıya gösterildi. Görseli göremezsin.]"
# Kullanıcının eklediği görselin yerine geçen yazı (aynı dosya, ATTACHED_NOTE).
ATTACHED_NOTE = "[Kullanıcı bu mesaja görsel ekledi, görsel bu istekte gönderilmedi.]"
PARALLEL = 2


@dataclass(frozen=True)
class Outcome:
    drawing: str | None
    seconds: float
    error: str | None = None


def image_section(path: Path) -> str:
    """Prompt dosyasındaki son metin görsel bölümüdür."""
    sections: list[str] = re.findall(r"```text\n(.*?)```", path.read_text(encoding="utf-8"), re.S)
    return sections[-1].strip()


def _say(line: str) -> None:
    sys.stdout.write(f"{line}\n")


async def ask_router(
    gateway: LiteLLMGateway,
    target: Target,
    meter: Meter,
    system_prompt: str,
    messages: Sequence[ChatMessage],
) -> str:
    """Yönlendiricinin sorusunu servisin kendi koduyla sorar ve harcamasını sayaca yazar."""
    recent = recent_messages(messages)
    tokens = estimate_input_tokens([system_prompt, *(message.text for message in recent)])
    worst = worst_case_cost(tokens, MAX_OUTPUT_TOKENS, [target.price])
    if not meter.reserve(worst):
        raise SystemExit("Harcama sınırına gelindi")
    result: dict[str, Any]
    try:
        answer, finished = await gateway.ask_json(
            target.gateway_name,
            system_prompt,
            recent,
            MAX_OUTPUT_TOKENS,
            cast(ReasoningEffort, target.effort),
            ANSWER_SCHEMA,
        )
    except ProviderError as error:
        cost = worst if error.may_be_billed else 0
        result = {"error": error.reason, "charged": error.may_be_billed, "cost": cost}
        meter.settle(worst, request_row(target.code, target.effort, result))
        raise
    usage = finished.usage
    if usage is None:
        result = {"error": "unfinished", "charged": True, "cost": worst}
    else:
        result = {
            "finish_reason": finished.reason,
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cached_input_tokens": usage.cached_input_tokens,
            "cache_write_tokens": usage.cache_write_tokens,
            "reasoning_tokens": usage.reasoning_tokens,
            "cost": usage_cost(usage, target.price),
        }
    meter.settle(worst, request_row(target.code, target.effort, result))
    return answer


def _lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


async def _ask(
    gateway: LiteLLMGateway, target: Target, meter: Meter, prompt: Path, case: dict[str, Any]
) -> Outcome:
    texts = [
        text.replace("{IMG}", IMAGE_NOTE).replace("{ATTACHED}", ATTACHED_NOTE)
        for text in [*case["history"], case["message"]]
    ]
    messages = [
        ChatMessage("user" if position % 2 == 0 else "assistant", text)
        for position, text in enumerate(texts)
    ]
    started = time.monotonic()
    try:
        system_prompt = f"{image_section(prompt)}\n\n{TASK_SECTION}"
        answer = await ask_router(gateway, target, meter, system_prompt, messages)
        return Outcome(read_decision(answer).drawing, time.monotonic() - started)
    except (ProviderError, UnreadableAnswerError) as error:
        return Outcome(None, time.monotonic() - started, repr(error))


async def main(args: argparse.Namespace) -> None:
    cases = [json.loads(line) for line in SENTENCES.read_text(encoding="utf-8").splitlines()]
    gateway = LiteLLMGateway(LITELLM_URL, read_master_key())
    limit = asyncio.Semaphore(PARALLEL)
    target = load_target(args.model, args.effort, load_prompt(None))

    async def ask(case: dict[str, Any]) -> Outcome:
        async with limit:
            return await _ask(gateway, target, meter, args.prompt, case)

    with Meter(f"Görsel isteği denemesi, {target.code} {target.effort}") as meter:
        outcomes = await asyncio.gather(*(ask(case) for case in cases))
    await gateway.aclose()
    report(cases, outcomes)


def report(cases: list[dict[str, Any]], outcomes: list[Outcome]) -> None:
    pairs = list(zip(cases, outcomes, strict=True))
    wrong = [(c, o) for c, o in pairs if c["draws"] != (o.drawing is not None)]
    seconds = sorted(outcome.seconds for outcome in outcomes)
    late = sum(second > TIME_LIMIT_SECONDS for second in seconds)
    _say(f"Doğru karar: {len(pairs) - len(wrong)} / {len(pairs)}")
    _say(f"Ortanca süre {statistics.median(seconds):.2f} sn, en uzunu {seconds[-1]:.2f} sn")
    _say(f"Süre sınırını aşan: {late}, hata veren: {sum(o.error is not None for o in outcomes)}")
    for case, outcome in wrong:
        _say(f"  YANLIŞ  {case['message']}  ->  {outcome.error or outcome.drawing}")
    for case, outcome in pairs:
        drawing = _lower(outcome.drawing or "")
        missing = [word for word in case["mentions"] if _lower(word) not in drawing]
        if outcome.drawing and missing:
            _say(f"  EKSİK {missing}  {case['message']}  ->  {outcome.drawing}")
        if "önceki" in drawing or "previous" in drawing:
            _say(f"  ÖNCEKİNE ATIF  {case['message']}  ->  {outcome.drawing}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, help="modelin katalogdaki kodu")
    parser.add_argument("--effort", choices=["none", "low", "medium"], default="none")
    parser.add_argument("--prompt", type=Path, default=PROMPT)
    asyncio.run(main(parser.parse_args()))
