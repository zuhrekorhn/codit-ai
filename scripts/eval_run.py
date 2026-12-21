"""Soru setini bir modele sorar, cevapları süresi ve maliyetiyle dosyaya yazar (#313).

İstekler doğrudan LiteLLM'e gider, kullanım kayıtlarına karışmaz. Düşünme ayarı katalogdan değil
--effort değerinden gelir. Fiyatlar model kataloğundan okunur.

GERÇEK MODELDE HER İSTEK ÜCRETLİDİR. Betik, eval-results/ klasöründeki bütün sınavların toplam
harcaması --budget değerine gelince durur. Önce --sample ile birkaç soru denenir.

Sistem promptu model veritabanından okunur: yayındaki sürüm ya da --prompt-version ile verilen.
Yeni bir sürümü yayına almadan önce soru seti onunla çalıştırılır, sonuç panelde sürümün notuna
yazılır.

Cevaplar eval-results/<set>/<model>_<düşünme ayarı>.jsonl dosyasına eklenir. v1 dışındaki
sürümlerde adın sonunda sürüm de olur (_v3). Betik yeniden çalışınca yalnızca cevapsız kalan
soruları sorar. Klasör repoya girmez.

Önce apps ve llm profilleri açılır (infra/README.md). Sonra repo kökünden:
    uv run python scripts/eval_run.py --model fake-chat --effort none
    uv run python scripts/eval_run.py --model gpt-6-luna --effort low --sample 12
    uv run python scripts/eval_run.py --model gpt-6-luna --effort low
    uv run python scripts/eval_run.py --model gpt-6-luna --effort low --prompt-version v2
"""

import argparse
import asyncio
import io
import json
import subprocess
import sys
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import chain, zip_longest
from pathlib import Path
from typing import Any

import httpx2
from model_service.domain.pricing import (
    TokenPrice,
    estimate_input_tokens,
    price_at,
    worst_case_cost,
)
from model_service.domain.system_prompt import SystemPrompt, version_label, version_number
from model_service.domain.usage import TokenUsage, usage_cost

ROOT = Path(__file__).resolve().parents[1]
SETS = ROOT / "services" / "model" / "evals"
RESULTS = ROOT / "eval-results"
LITELLM_URL = "http://127.0.0.1:4000"

MICROCENTS_PER_DOLLAR = 100_000_000
# Düşünme de bu sınırdan düşer. Kısa olsaydı düşünen modelin cevabı boş kalabilirdi.
MAX_OUTPUT_TOKENS = 16_000
# Düşünen model uzun süre hiçbir şey göndermeyebilir. Sitedeki sınır 60 saniye.
SILENCE_SECONDS = 180.0

Question = dict[str, Any]

# Puanlayan betik son satırdaki cevabı arar. Diğer türlere bir şey eklenmez.
ANSWER_FORMATS = {
    "choice": "Cevabının son satırına yalnızca doğru şıkkın harfini şu biçimde yaz: Cevap: A",
    "number": "Cevabının son satırına yalnızca sonucu, birimsiz, şu biçimde yaz: Cevap: 42",
}

PRICES_SQL = """
SELECT json_agg(json_build_object(
    'code', m.code, 'gateway_name', m.gateway_model_name, 'valid_from', p.valid_from,
    'input', p.input_per_mtok, 'output', p.output_per_mtok,
    'cache_read', p.cache_read_per_mtok, 'cache_write', p.cache_write_per_mtok))
FROM tbl_models m JOIN tbl_model_prices p ON p.model_id = m.id
WHERE m.kind = 'text'
"""
# Sürüm verilmezse yayındaki sürüm, yani id'si en büyük yayın satırı.
PROMPT_SQL = """
SELECT json_build_object('version', s.version, 'text', s.text)
FROM tbl_system_prompts s
WHERE s.version = coalesce({version}, (
    SELECT p.version FROM tbl_system_prompt_publications p ORDER BY p.id DESC LIMIT 1))
"""


@dataclass(frozen=True)
class Target:
    """Sınava giren model, ayarı ve sistem promptunun sürümü."""

    code: str
    gateway_name: str
    price: TokenPrice
    effort: str
    prompt: SystemPrompt


class AskError(Exception):
    """Cevap alınamadı. charged, sağlayıcının ücret almış olabileceğini söyler."""

    def __init__(self, reason: str, *, charged: bool) -> None:
        super().__init__(reason)
        self.reason = reason
        self.charged = charged


def dollars(cost: int) -> str:
    """USD mikro-cent tutarı dolar olarak yazar."""
    ten_thousandths = cost * 10_000 // MICROCENTS_PER_DOLLAR
    return f"{ten_thousandths // 10_000},{ten_thousandths % 10_000:04d} $"


def read_lines(path: Path) -> Iterator[dict[str, Any]]:
    if path.exists():
        with path.open(encoding="utf-8") as file:
            for line in file:
                yield json.loads(line)


def load_questions(set_name: str) -> list[Question]:
    return list(read_lines(SETS / set_name / "questions.jsonl"))


def sample(questions: Sequence[Question], count: int) -> list[Question]:
    """Her kaynaktan sırayla birer soru alır. Aynı sayı hep aynı soruları verir."""
    by_source: dict[str, list[Question]] = {}
    for question in questions:
        by_source.setdefault(question["source"], []).append(question)
    mixed = chain.from_iterable(zip_longest(*by_source.values()))
    return [question for question in mixed if question is not None][:count]


def spent(results: Path) -> int:
    """Klasördeki gerçek sınavların toplam harcaması, USD mikro-cent. Sahte modeller ücretsizdir."""
    paths = [path for path in results.rglob("*.jsonl") if not path.name.startswith("fake-")]
    return sum(line["cost"] for path in paths for line in read_lines(path))


def prompt_for(question: Question) -> str:
    parts = [question["prompt"]]
    if question["scoring"] == "choice":
        pairs = zip("ABCD", question["choices"], strict=True)
        parts.append("\n".join(f"{letter}) {choice}" for letter, choice in pairs))
    if question["scoring"] in ANSWER_FORMATS:
        parts.append(ANSWER_FORMATS[question["scoring"]])
    return "\n\n".join(parts)


def request_body(question: Question, target: Target) -> dict[str, Any]:
    return {
        "model": target.gateway_name,
        "messages": [
            {"role": "system", "content": target.prompt.text},
            {"role": "user", "content": prompt_for(question)},
        ],
        "reasoning_effort": target.effort,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "stream": True,
        "stream_options": {"include_usage": True},
    }


def worst_cost(question: Question, price: TokenPrice) -> int:
    """Sorunun tutabileceği en yüksek maliyet."""
    tokens = estimate_input_tokens([prompt_for(question)])
    return worst_case_cost(tokens, MAX_OUTPUT_TOKENS, [price])


async def ask(http: httpx2.AsyncClient, target: Target, question: Question) -> dict[str, Any]:
    """Tek soruyu sorar. Süreler kullanıcının beklediği gibi, isteğin başından ölçülür."""
    started = time.monotonic()
    text: list[str] = []
    first_text_ms = finish_reason = usage = None
    body = request_body(question, target)
    try:
        async with http.stream("POST", "/v1/chat/completions", json=body) as response:
            if response.status_code != 200:
                raise AskError(str(response.status_code), charged=response.status_code >= 500)
            async for chunk in _chunks(response):
                usage = chunk.get("usage") or usage
                for choice in chunk.get("choices", []):
                    finish_reason = choice.get("finish_reason") or finish_reason
                    if content := choice.get("delta", {}).get("content"):
                        first_text_ms = first_text_ms or _elapsed_ms(started)
                        text.append(content)
    except httpx2.ConnectError as error:
        raise AskError("ConnectError", charged=False) from error
    except httpx2.TransportError as error:
        raise AskError(type(error).__name__, charged=True) from error
    if finish_reason is None or usage is None:
        raise AskError("unfinished", charged=True)
    return {
        "answer": "".join(text),
        "finish_reason": finish_reason,
        "first_text_ms": first_text_ms,
        "total_ms": _elapsed_ms(started),
        **_costs(usage, target.price),
    }


def _elapsed_ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


def _costs(usage: dict[str, Any], price: TokenPrice) -> dict[str, int]:
    cached = usage.get("prompt_tokens_details") or {}
    tokens = TokenUsage(
        input_tokens=usage["prompt_tokens"],
        output_tokens=usage["completion_tokens"],
        cached_input_tokens=cached.get("cached_tokens") or 0,
        cache_write_tokens=cached.get("cache_creation_tokens") or 0,
    )
    details = usage.get("completion_tokens_details") or {}
    return {
        "input_tokens": tokens.input_tokens,
        "output_tokens": tokens.output_tokens,
        "reasoning_tokens": details.get("reasoning_tokens") or 0,
        "cost": usage_cost(tokens, price),
    }


async def _chunks(response: httpx2.Response) -> Any:
    # aiter_lines kullanılmaz, cevabın içindeki U+2028 gibi karakterlerde de satır böler.
    buffer = b""
    async for part in response.aiter_bytes():
        *lines, buffer = (buffer + part).split(b"\n")
        for line in lines:
            data = line.removeprefix(b"data:").strip()
            if line.startswith(b"data:") and data != b"[DONE]":
                chunk = json.loads(data)
                if chunk.get("error"):
                    raise AskError("stream_error", charged=True)
                yield chunk


async def ask_all(
    http: httpx2.AsyncClient,
    target: Target,
    questions: Sequence[Question],
    output: Path,
    budget: int,
    parallel: int,
) -> None:
    """Cevapsız soruları sorar ve her cevabı geldiği anda dosyaya ekler.

    Soru ancak en pahalı haliyle bile sınırı aşmayacaksa sorulur. Yoldaki istekler de sayılır.
    """
    output.parent.mkdir(parents=True, exist_ok=True)
    answered = {line["id"] for line in read_lines(output) if "error" not in line}
    waiting = iter([question for question in questions if question["id"] not in answered])
    used = spent(output.parents[1])

    async def worker() -> None:
        nonlocal used
        for question in waiting:
            worst = worst_cost(question, target.price)
            if used + worst > budget:
                sys.stdout.write(f"Harcama sınırına gelindi, {question['id']} sorulmadı.\n")
                return
            used += worst
            try:
                result = await ask(http, target, question)
            except AskError as error:
                result = {"error": error.reason, "cost": worst if error.charged else 0}
            used += result["cost"] - worst
            line = {
                "id": question["id"],
                "model": target.code,
                "effort": target.effort,
                "system_prompt_version": target.prompt.version,
                "asked_at": datetime.now(UTC).isoformat(timespec="seconds"),
                **result,
            }
            with output.open("a", encoding="utf-8", newline="\n") as file:
                file.write(json.dumps(line, ensure_ascii=False) + "\n")
            outcome = f"HATA {result['error']}" if "error" in result else dollars(result["cost"])
            sys.stdout.write(f"{question['id']}: {outcome}\n")

    async with asyncio.TaskGroup() as tasks:
        for _ in range(parallel):
            tasks.create_task(worker())


def query_model_db(sql: str) -> Any:
    """Sorguyu model veritabanında çalıştırır, tek satırlık JSON sonucunu döner."""
    command = ["docker", "compose", "exec", "-T", "postgres"]
    command += ["psql", "-U", "postgres", "-d", "model", "-At", "-c", sql]
    result = subprocess.run(  # noqa: S603 (sorgular bu dosyadan gelir)
        command, cwd=ROOT, capture_output=True, encoding="utf-8", check=False
    )
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or "Model veritabanı okunamadı")
    return json.loads(result.stdout) if result.stdout.strip() else None


def load_prompt(label: str | None) -> SystemPrompt:
    """Sistem promptunun sürümünü okur. label verilmezse yayındaki sürüm."""
    number = None if label is None else version_number(label)
    if label is not None and number is None:
        raise SystemExit(f"{label} geçerli bir sürüm adı değil, örnek: v3")
    row = query_model_db(PROMPT_SQL.format(version="NULL" if number is None else number))
    if row is None:
        raise SystemExit(f"{label or 'Yayındaki sürüm'} veritabanında yok")
    return SystemPrompt(version_label(row["version"]), row["text"])


def load_target(code: str, effort: str, prompt: SystemPrompt) -> Target:
    """Modelin geçit adını ve bugünkü fiyatını katalogdan okur."""
    rows = [row for row in query_model_db(PRICES_SQL) or [] if row["code"] == code]
    prices = {
        TokenPrice(
            row["input"],
            row["output"],
            row["cache_read"],
            row["cache_write"],
            datetime.fromisoformat(row["valid_from"]),
        )
        for row in rows
    }
    price = price_at(prices, datetime.now(UTC))
    if price is None:
        raise SystemExit(f"{code} katalogda yok ya da fiyatı başlamamış")
    return Target(code, rows[0]["gateway_name"], price, effort, prompt)


def read_master_key() -> str:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("LITELLM_MASTER_KEY="):
            return line.partition("=")[2].strip()
    raise SystemExit(".env dosyasında LITELLM_MASTER_KEY yok")


def summary(output: Path, asked: Sequence[Question], total: int) -> str:
    """Sorulan soruların maliyeti ve aynı ortalamayla bütün setin tahmini tutarı."""
    ids = {question["id"] for question in asked}
    done = [line for line in read_lines(output) if line["id"] in ids and "error" not in line]
    if not done:
        return "Hiç cevap yok.\n"
    cost = sum(line["cost"] for line in done)
    thinking = sum(line["reasoning_tokens"] for line in done) // len(done)
    cut = sum(line["finish_reason"] == "length" for line in done)
    return (
        f"\n{len(done)}/{len(ids)} soru cevaplandı, tutarı {dollars(cost)}.\n"
        f"Aynı ortalamayla {total} soru {dollars(cost * total // len(done))} tutar.\n"
        f"Soru başına ortalama {thinking} düşünme token'ı. Sınıra takılan cevap: {cut}.\n"
    )


def result_name(target: Target) -> str:
    """v1'in sonuçları sürüm eki olmadan yazılmıştı, onlar yeniden sorulmasın diye ad aynı kalır.
    Diğer sürümler kendi dosyasına yazılır, yoksa betik v1'de cevaplanan soruları atlardı."""
    suffix = "" if target.prompt.version == "v1" else f"_{target.prompt.version}"
    return f"{target.code}_{target.effort}{suffix}.jsonl"


async def run(args: argparse.Namespace) -> None:
    questions = load_questions(args.set)
    picked = sample(questions, args.sample) if args.sample else questions
    target = load_target(args.model, args.effort, load_prompt(args.prompt_version))
    output = RESULTS / args.set / result_name(target)
    headers = {"Authorization": f"Bearer {read_master_key()}"}
    timeout = httpx2.Timeout(10, read=SILENCE_SECONDS)
    async with httpx2.AsyncClient(base_url=LITELLM_URL, headers=headers, timeout=timeout) as http:
        budget = args.budget * MICROCENTS_PER_DOLLAR
        await ask_all(http, target, picked, output, budget, args.parallel)
    sys.stdout.write(summary(output, picked, len(questions)))
    sys.stdout.write(f"Bütün sınavların harcaması: {dollars(spent(RESULTS))}\n")


def main() -> None:
    # Windows'ta çıktı bir dosyaya ya da Git Bash'e giderken Türkçe harfler bozulmasın.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Soru setini bir modele sorar")
    parser.add_argument("--model", required=True, help="modelin katalogdaki kodu")
    parser.add_argument("--effort", required=True, choices=["none", "low", "medium", "high"])
    parser.add_argument("--set", default="tr-general-v1")
    parser.add_argument(
        "--prompt-version", help="sistem promptunun sürümü, ör. v3. Verilmezse yayındaki sürüm"
    )
    parser.add_argument("--sample", type=int, help="yalnızca bu kadar soru sor")
    parser.add_argument("--budget", type=int, default=10, help="toplam harcama sınırı, dolar")
    parser.add_argument("--parallel", type=int, default=5, help="aynı anda giden istek sayısı")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
