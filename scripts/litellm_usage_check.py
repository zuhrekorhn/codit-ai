"""LiteLLM'in kendi tahmin ettiği token sayısını hâlâ tanıyabildiğimi dener.

Sağlayıcı token sayısı göndermezse LiteLLM sayıyı metinden tahmin eder ve bunu söylemez. model
servisi bunu, gelen sayının ayrıntılarından anlar (model_service/adapters/litellm.py). LiteLLM
bu ayrıntıları değiştirirse tahmini tutar kesin görünmeye başlar ve hiçbir hata çıkmaz.

LiteLLM'in sürümünü değiştirince önce yeni kapsayıcıyı açıp bu betiği çalıştırırım. Sonuç TAMAM
ise aşağıdaki VERIFIED_VERSION'ı yeni sürüme çeviririm. Çevirmezsem testler kırmızı kalır.

    uv run python scripts/litellm_usage_check.py

İstekler kapsayıcının içindeki sahte bir sağlayıcıya gider, para harcanmaz.
"""

import io
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from model_service.adapters.litellm import token_usage

ROOT = Path(__file__).resolve().parents[1]
VERIFIED_VERSION = "v1.113.1"

# Sahte sağlayıcının yaptığı ve sayıyı LiteLLM'in tahmin edip etmediği.
EXPECTED = {
    "sayi-yok": True,
    "sayidan-once-koptu": True,
    # Sayı gerçektir ama ayrıntısı yoktur. LiteLLM'in tahmininden ayırt edilemez.
    "ayrintisiz": True,
    "dusunmedi": False,
    "dusundu": False,
}

# litellm kapsayıcısının içinde çalışır. Her durum için gelen sayıları yazar.
PROBE = """
import asyncio, json, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import litellm

TOTALS = {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}
INPUT = {"prompt_tokens_details": {"cached_tokens": 0}}
USAGES = {
    "sayi-yok": None,
    "sayidan-once-koptu": None,
    "ayrintisiz": TOTALS,
    "dusunmedi": TOTALS | INPUT | {"completion_tokens_details": {"reasoning_tokens": 0}},
    "dusundu": TOTALS | INPUT | {"completion_tokens_details": {"reasoning_tokens": 1}},
}

class Provider(BaseHTTPRequestHandler):
    def do_POST(self):
        case = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["model"]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        if case == "sayidan-once-koptu":
            # Söz verilen boy gelmeden bağlantı kapanır.
            self.send_header("Content-Length", "99999")
        self.end_headers()
        self.send(case, [{"index": 0, "delta": {"role": "assistant", "content": "merhaba"}}])
        self.send(case, [{"index": 0, "delta": {}, "finish_reason": "stop"}])
        if case == "sayidan-once-koptu":
            return
        if USAGES[case]:
            self.send(case, [], usage=USAGES[case])
        self.wfile.write(b"data: [DONE]\\n\\n")

    def send(self, model, choices, **extra):
        chunk = {"id": "x", "object": "chat.completion.chunk", "created": 1, "model": model}
        line = json.dumps(chunk | {"choices": choices} | extra)
        self.wfile.write(f"data: {line}\\n\\n".encode())

    def log_message(self, *args):
        pass

async def ask(case, port):
    stream = await litellm.acompletion(
        model=f"openai/{case}", api_base=f"http://127.0.0.1:{port}/v1", api_key="yok",
        messages=[{"role": "user", "content": "selam"}], stream=True,
        stream_options={"include_usage": True}, num_retries=0,
    )
    usage = None
    async for chunk in stream:
        usage = chunk.model_dump(exclude_none=True).get("usage") or usage
    return usage

async def main():
    server = HTTPServer(("127.0.0.1", 0), Provider)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(json.dumps({case: await ask(case, server.server_port) for case in USAGES}))

asyncio.run(main())
"""


def problems(usages: dict[str, dict[str, Any]]) -> list[str]:
    """Beklenenden farklı çıkan durumlar. Liste boşsa deneme geçmiştir."""
    return [
        f"{case}: LiteLLM'in tahmini mi? Beklenen {expected}, bulunan {not expected}"
        for case, expected in EXPECTED.items()
        if token_usage(usages[case]).counted_by_gateway is not expected
    ]


def main() -> None:
    # Windows'ta çıktı bir dosyaya ya da Git Bash'e giderken Türkçe harfler bozulmasın.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    result = subprocess.run(  # noqa: S603 (argümanlar bu dosyadan gelir)
        ["docker", "compose", "--profile", "*", "exec", "-T", "litellm", "python", "-c", PROBE],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or "litellm kapsayıcısında deneme başarısız")
    # LiteLLM kendi uyarılarını da yazabilir, sonuç son satırdadır.
    found = problems(json.loads(result.stdout.splitlines()[-1]))
    for problem in found:
        sys.stdout.write(f"HATA   {problem}\n")
    if found:
        raise SystemExit(1)
    sys.stdout.write("TAMAM  LiteLLM'in kendi tahmin ettiği sayılar tanınıyor\n")


if __name__ == "__main__":
    main()
