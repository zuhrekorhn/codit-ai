"""Modele gönderilen görselin kaç token sayıldığını ölçer (ADR 0021).

Kredi mesajdan önce ayrılırken görsel başına sabit bir token sayılıyor. Modelin gerçekte saydığı
bundan fazlaysa ayrılan kredi yetmez. OpenAI'ın belgesi bütün modelleri saymadığı için her yeni
modelde bu betiği çalıştırırım. Model görselin rengini de söyler, yani görseli gerçekten görür.

GERÇEK MODELDE HER İSTEK ÜCRETLİDİR. Bir model en çok birkaç sent tutar, betik 0,20
dolarda durur. Harcama panele yazılır (scripts/meter.py).

    uv run python scripts/image_input_check.py --model gpt-6-luna
"""

import argparse
import base64
import io
import struct
import sys
import zlib
from dataclasses import dataclass
from typing import Any

import httpx2
from eval_run import LITELLM_URL, load_target, read_master_key
from meter import MICROCENTS_PER_DOLLAR, Meter, request_row
from model_service.domain.pricing import TokenPrice, worst_case_cost
from model_service.domain.system_prompt import SystemPrompt
from model_service.domain.usage import TokenUsage, usage_cost

# OpenAI'ın belgesindeki üst sınır: en çok 2.500 parça, parça başına 1,2 token.
CEILING = 3_000
# Kredi hesabı mesaj başına 10 token daha sayıyor. Birkaç token'lık sapma onun içinde kalır.
MARGIN = 10
LIMIT = 20 * MICROCENTS_PER_DOLLAR // 100
MAX_OUTPUT_TOKENS = 500
# Belgedeki en büyük sayı. Model ayrıntı ayarını yok sayarsa görsel bu kadar tutabilir.
WORST_IMAGE_TOKENS = 36_000
SIZES = [(512, 512), (1024, 1024), (2048, 1536), (2048, 2048), (4096, 512)]
QUESTION = "Görselin rengini tek kelimeyle yaz."


@dataclass(frozen=True)
class Answer:
    text: str
    usage: TokenUsage


def red_png(width: int, height: int) -> bytes:
    """Tek renk bir PNG. Görsel kütüphanesi gerekmesin diye elle yazılır."""

    def chunk(name: bytes, data: bytes) -> bytes:
        body = name + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = (b"\x00" + b"\xdc\x14\x14" * width) * height
    return b"".join(
        (
            b"\x89PNG\r\n\x1a\n",
            chunk(b"IHDR", header),
            chunk(b"IDAT", zlib.compress(pixels)),
            chunk(b"IEND", b""),
        )
    )


def request_body(path: str, model: str, images: list[bytes]) -> dict[str, Any]:
    """Servisin kullandığı iki ucun gövdesi: aramasız cevap ve aramalı cevap."""
    urls = [f"data:image/png;base64,{base64.b64encode(image).decode()}" for image in images]
    if path == "/v1/responses":
        parts: list[dict[str, Any]] = [
            {"type": "input_image", "image_url": url, "detail": "high"} for url in urls
        ]
        content = [*parts, {"type": "input_text", "text": QUESTION}]
        return {
            "model": model,
            "input": [{"role": "user", "content": content}],
            "max_output_tokens": MAX_OUTPUT_TOKENS,
            "reasoning": {"effort": "low"},
            "store": False,
        }
    parts = [{"type": "image_url", "image_url": {"url": url, "detail": "high"}} for url in urls]
    return {
        "model": model,
        "messages": [{"role": "user", "content": [*parts, {"type": "text", "text": QUESTION}]}],
        "max_tokens": MAX_OUTPUT_TOKENS,
        "reasoning_effort": "low",
    }


def read_answer(path: str, answer: dict[str, Any]) -> Answer:
    usage = answer["usage"]
    if path == "/v1/responses":
        texts = [
            part["text"]
            for item in answer["output"]
            if item["type"] == "message"
            for part in item["content"]
        ]
        tokens, details = (usage["input_tokens"], usage["output_tokens"]), "input_tokens_details"
        text = "".join(texts)
    else:
        text = answer["choices"][0]["message"]["content"] or ""
        tokens, details = (
            (usage["prompt_tokens"], usage["completion_tokens"]),
            "prompt_tokens_details",
        )
    found = usage.get(details) or {}
    return Answer(
        text.strip(),
        TokenUsage(
            *tokens,
            cached_input_tokens=found.get("cached_tokens") or 0,
            cache_write_tokens=found.get("cache_write_tokens") or 0,
        ),
    )


class Checker:
    def __init__(self, http: httpx2.Client, meter: Meter, model: str, price: TokenPrice) -> None:
        self._http = http
        self._meter = meter
        self._model = model
        self._price = price

    def ask(self, path: str, gateway_name: str, images: list[bytes]) -> Answer:
        tokens = 200 + WORST_IMAGE_TOKENS * len(images)
        worst = worst_case_cost(tokens, MAX_OUTPUT_TOKENS, [self._price])
        if not self._meter.reserve(worst):
            raise SystemExit("Harcama sınırına gelindi")
        response = self._http.post(path, json=request_body(path, gateway_name, images))
        if response.status_code != 200:
            failed = {"error": str(response.status_code), "charged": False, "cost": 0}
            self._meter.settle(worst, request_row(self._model, "low", failed))
            raise SystemExit(f"{path}: {response.status_code} {response.text[:300]}")
        answer = read_answer(path, response.json())
        usage = answer.usage
        result = {
            "cost": usage_cost(usage, self._price),
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cached_input_tokens": usage.cached_input_tokens,
            "cache_write_tokens": usage.cache_write_tokens,
            "finish_reason": "stop",
        }
        self._meter.settle(worst, request_row(self._model, "low", result))
        return answer


def main() -> None:
    # Windows'ta çıktı bir dosyaya ya da Git Bash'e giderken Türkçe harfler bozulmasın.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Görselin kaç token sayıldığını ölçer")
    parser.add_argument("--model", required=True, help="modelin katalogdaki kodu")
    parser.add_argument("--sizes", type=int, default=len(SIZES), help="kaç boyut denenecek")
    args = parser.parse_args()
    target = load_target(args.model, "low", SystemPrompt("yok", ""))
    headers = {"Authorization": f"Bearer {read_master_key()}"}
    is_over = False
    with (
        httpx2.Client(base_url=LITELLM_URL, headers=headers, timeout=120) as http,
        Meter(f"Görsel token ölçümü, {args.model}", LIMIT) as meter,
    ):
        checker = Checker(http, meter, args.model, target.price)
        for path in ("/v1/chat/completions", "/v1/responses"):
            empty = checker.ask(path, target.gateway_name, []).usage.input_tokens
            for width, height in SIZES[: args.sizes]:
                answer = checker.ask(path, target.gateway_name, [red_png(width, height)])
                tokens = answer.usage.input_tokens - empty
                is_over = is_over or tokens > CEILING + MARGIN
                sys.stdout.write(f"{path} {width}x{height}: {tokens} token, {answer.text}\n")
    if is_over:
        sys.stdout.write(f"HATA   Bir görsel {CEILING} token'ı aştı\n")
        raise SystemExit(1)
    sys.stdout.write(f"TAMAM  Görseller {CEILING} token'ı aşmıyor\n")


if __name__ == "__main__":
    main()
