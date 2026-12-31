"""İlk Claude modeline giden isteğin LiteLLM'den doğru geçtiğini dener.

LiteLLM, firmanın tanımadığı bir alanı görünce isteği göndermeden reddeder. Önbellek işaretini ya
da token sayılarını farklı iletirse de hata çıkmaz, yalnızca tutar yanlış olur. Burada servisin
gerçekten gönderdiği gövdeyi config.prod.yaml'daki satırla sahte bir firmaya yolluyorum.

LiteLLM'in sürümünü değiştirince önce yeni kapsayıcıyı açıp bu betiği çalıştırırım. Sonuç TAMAM
ise aşağıdaki VERIFIED_VERSION'ı yeni sürüme çeviririm. Çevirmezsem testler kırmızı kalır.

    uv run python scripts/litellm_claude_check.py

İstekler kapsayıcının içindeki sahte sunucuya gider, para harcanmaz. Gerçek Claude'un cevabını
bununla denemiş olmuyorum, onu anahtar gelince yapacağım.
"""

import io
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml
from model_service.adapters.litellm import chat_body, token_usage
from model_service.domain.message import ChatMessage
from model_service.domain.usage import TokenUsage

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "infra/litellm/config.prod.yaml"
VERIFIED_VERSION = "1.114.2"

MARK = {"type": "ephemeral"}
MESSAGES = [
    ChatMessage("user", "Bir"),
    ChatMessage("assistant", "İki"),
    ChatMessage("user", "Üç"),
]
CLAUDE = "anthropic/claude-haiku-5-5"
OLD_CLAUDE = "anthropic/claude-haiku-4-5"
GEMINI = "gemini/gemini-3-flash"
BODIES = {
    CLAUDE: chat_body(CLAUDE, "Kısa yaz.", MESSAGES, 1_000, "low", cache_prompt=True),
    OLD_CLAUDE: chat_body(OLD_CLAUDE, "Kısa yaz.", MESSAGES, 1_000, "none", cache_prompt=True),
    GEMINI: chat_body(GEMINI, "Kısa yaz.", MESSAGES, 1_000, "low"),
}
# Sahte Claude 10 yeni, 200 yazılan ve 3.000 okunan giriş token'ı bildirir.
EXPECTED_USAGE = TokenUsage(3_210, 7, cached_input_tokens=3_000, cache_write_tokens=200)

# litellm kapsayıcısının içinde çalışır. Firmaya giden gövdeleri ve gelen sayıları yazar.
PROBE = """
import asyncio, json, sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from litellm import Router

EVENTS = [
    {"type": "message_start", "message": {
        "id": "m", "type": "message", "role": "assistant", "model": "m", "content": [],
        "stop_reason": None, "usage": {
            "input_tokens": 10, "cache_creation_input_tokens": 200,
            "cache_read_input_tokens": 3000, "output_tokens": 1}}},
    {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Dört"}},
    {"type": "content_block_stop", "index": 0},
    {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 7}},
    {"type": "message_stop"},
]
sent = []

class Provider(BaseHTTPRequestHandler):
    def do_POST(self):
        sent.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for event in EVENTS:
            self.wfile.write(f"event: {event['type']}\\ndata: {json.dumps(event)}\\n\\n".encode())

    def log_message(self, *args):
        pass

async def ask(router, body):
    sent.clear()
    usage = error = None
    try:
        async for chunk in await router.acompletion(**body):
            usage = chunk.model_dump(exclude_none=True).get("usage") or usage
    except Exception as caught:
        error = type(caught).__name__
    return {"sent": sent[0] if sent else None, "usage": usage, "error": error}

async def main():
    server = HTTPServer(("127.0.0.1", 0), Provider)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}"
    given = json.load(sys.stdin)
    for row in given["rows"]:
        params = row["litellm_params"]
        params.pop("litellm_credential_name")
        params.update(api_base=address, base_url=address, api_key="yok")
    router = Router(model_list=given["rows"], num_retries=0)
    print(json.dumps({name: await ask(router, body) for name, body in given["bodies"].items()}))

asyncio.run(main())
"""


def problems(results: dict[str, dict[str, Any]]) -> list[str]:
    """Beklenenden farklı çıkanlar. Liste boşsa deneme geçmiştir."""
    refused = [
        f"{name}: istek firmaya gitmedi ({result['error']})"
        for name, result in results.items()
        if result["sent"] is None
    ]
    if refused:
        return refused
    found = []
    claude, old = results[CLAUDE], results[OLD_CLAUDE]
    if _marked(claude["sent"]) != ["Kısa yaz.", "Üç"]:
        found.append(f"{CLAUDE}: işaretli metinler {_marked(claude['sent'])}")
    if claude["usage"] is None or token_usage(claude["usage"]) != EXPECTED_USAGE:
        found.append(f"{CLAUDE}: token sayıları {claude['usage']}")
    if old["sent"].get("thinking") is not None:
        found.append(f"{OLD_CLAUDE}: düşünme kapalıyken {old['sent']['thinking']} gitti")
    return found


def _marked(sent: dict[str, Any]) -> list[str]:
    parts = [*sent["system"], *(part for item in sent["messages"] for part in item["content"])]
    return [part["text"] for part in parts if part.get("cache_control") == MARK]


def main() -> None:
    # Windows'ta çıktı bir dosyaya ya da Git Bash'e giderken Türkçe harfler bozulmasın.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    rows = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["model_list"]
    given = {
        "rows": [row for row in rows if row["model_name"] in ("anthropic/*", "gemini/*")],
        "bodies": BODIES,
    }
    result = subprocess.run(  # noqa: S603 (argümanlar bu dosyadan gelir)
        ["docker", "compose", "--profile", "*", "exec", "-T", "litellm", "python", "-c", PROBE],  # noqa: S607
        cwd=ROOT,
        input=json.dumps(given),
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
    sys.stdout.write("TAMAM  Claude ve Gemini isteği LiteLLM'den beklediğim gibi geçiyor\n")


if __name__ == "__main__":
    main()
