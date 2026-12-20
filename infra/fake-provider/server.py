"""Sahte sağlayıcı: OpenAI gibi konuşur ama yavaş akar, hata verir ya da cevabı yarıda keser.

LiteLLM'in kendi sahte modeli cevabı bir anda döker, akarken kopan bağlantı onunla denenemez.
Bu betik LiteLLM'in arkasında durur (infra/litellm/config.yaml) ve yalnızca geliştirmede açılır.
Ek paket istemez. Log'a yalnızca modelin adını ve sonucu yazar, mesajın içeriğini yazmaz.

    fake-slow   40 saniye boyunca yarım saniyede bir kelime gönderir
    fake-error  hiç başlamadan 503 döner
    fake-cut    birkaç kelimeden sonra bağlantıyı kapatır

Aynı betik birden çok sağlayıcı hesabı gibi de davranır. Hesabı adresin ilk parçası söyler,
hangi model istenirse istensin sonuç hesaba göre değişir:

    /busy/v1    hız sınırı dolmuş hesap, hemen 429 döner
    /down/v1    çökmüş hesap, hemen 503 döner
    /steady/v1  sağlam hesap, bir saniye sonra kısa bir cevap verir

Görsel isteği /v1/images/generations adresine gelir. Görsel küçük, tek renkli bir PNG'dir ve
token sayıları OpenAI'ınki gibi boyuta ve kaliteye göre sabittir:

    gpt-image-fake           görseli ve token sayılarını döner
    gpt-image-fake-no-usage  görseli döner, token sayısı göndermez
    gpt-image-fake-reject    400 döner, OpenAI'ın içerik kuralına takılan isteği gibi
    gpt-image-fake-slow      40 saniye bekler, sonra görseli döner
"""

import base64
import json
import struct
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

PORT = 9000
WORDS = 80
CUT_AFTER_WORDS = 5
SECONDS_PER_WORD = 0.5
# Hep hata veren hesaplar ve döndükleri durum kodu.
BROKEN_ACCOUNTS = {"busy": 429, "down": 503}
# Sağlam hesap hatadan yavaş cevap verir. Gerçekte de öyledir ve devre kesicinin sorunu
# yalnızca bu farkla ortaya çıkar: hızlı hatalar, yavaş başarıların önüne geçer.
STEADY_DELAY_SECONDS = 1.0
SLOW_IMAGE_SECONDS = 40.0
# Görselin token sayısı, OpenAI'ın gpt-image-1 için yazdığı değerler. Seed'deki boyut tablosu
# (services/model/model_service/seed.py) aynı sayıları taşır.
IMAGE_TOKENS = {
    ("1024x1024", "low"): 272,
    ("1536x1024", "low"): 400,
    ("1024x1536", "low"): 408,
    ("1024x1024", "medium"): 1056,
    ("1536x1024", "medium"): 1568,
    ("1024x1536", "medium"): 1584,
}
# Metnin token sayısı yerine sabit bir sayı. Gerçekte kısa metin 34 token tuttu (#350).
PROMPT_TOKENS = 34


def _png(red: int, green: int, blue: int, side: int = 8) -> bytes:
    """Ek paket olmadan tek renkli bir PNG."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    header = struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0)
    rows = b"".join(b"\x00" + bytes((red, green, blue)) * side for _ in range(side))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


IMAGE = base64.b64encode(_png(91, 75, 255)).decode()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        """Sağlık kontrolü."""
        self._head(200, "text/plain")

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        model = body["model"]
        account = self.path.split("/")[1]
        if self.path.endswith("/images/generations"):
            result = self._image(body)
        elif account in BROKEN_ACCOUNTS:
            result = self._fail(BROKEN_ACCOUNTS[account])
        elif account == "steady":
            time.sleep(STEADY_DELAY_SECONDS)
            result = self._stream(model, words=1)
        elif model == "fake-error":
            result = self._fail(503)
        else:
            result = self._stream(model, words=WORDS)
        # Hesapsız adres /v1 ile başlar.
        name = model if account == "v1" else f"{model}/{account}"
        print(f"{name} {result}", flush=True)  # noqa: T201 (betiğin tek log'u bu)

    def _image(self, body: dict[str, Any]) -> str:
        """Görsel isteğinin cevabı. Metin (prompt) okunmaz ve yazılmaz."""
        model = body["model"]
        if model == "gpt-image-fake-reject":
            return self._fail(400)
        if model == "gpt-image-fake-slow":
            time.sleep(SLOW_IMAGE_SECONDS)
        answer: dict[str, Any] = {"created": int(time.time()), "data": [{"b64_json": IMAGE}]}
        if model != "gpt-image-fake-no-usage":
            key = (str(body.get("size")), str(body.get("quality")))
            output_tokens = IMAGE_TOKENS.get(key, 272)
            answer["usage"] = {
                "input_tokens": PROMPT_TOKENS,
                "output_tokens": output_tokens,
                "total_tokens": PROMPT_TOKENS + output_tokens,
                "input_tokens_details": {"text_tokens": PROMPT_TOKENS, "image_tokens": 0},
            }
        self._head(200, "application/json")
        try:
            self.wfile.write(json.dumps(answer).encode())
        except OSError:
            # Süresi dolan istemci bağlantıyı kapattı.
            return "disconnected"
        return f"image {body.get('size')} {body.get('quality')}"

    def _fail(self, status: int) -> str:
        self._head(status, "application/json")
        self.wfile.write(b'{"error": {"message": "this fake always fails"}}')
        return "failed"

    def _stream(self, model: str, words: int) -> str:
        self._head(200, "text/event-stream")
        try:
            for number in range(1, words + 1):
                self._send(model, [{"index": 0, "delta": {"content": f"kelime{number} "}}])
                if model == "fake-cut" and number == CUT_AFTER_WORDS:
                    return "cut"
                time.sleep(SECONDS_PER_WORD)
            self._send(model, [{"index": 0, "delta": {}, "finish_reason": "stop"}])
            usage = {
                "prompt_tokens": 10,
                "completion_tokens": words,
                "total_tokens": words + 10,
                # OpenAI ayrıntıları hep gönderir. Gönderilmezse sayı LiteLLM'in tahmini sanılır.
                "prompt_tokens_details": {"cached_tokens": 0},
                "completion_tokens_details": {"reasoning_tokens": 0},
            }
            self._send(model, [], usage=usage)
            self.wfile.write(b"data: [DONE]\n\n")
        except OSError:
            # Karşı taraf bağlantıyı kapattı. Durdurulan cevapta beklenen sonuç budur.
            return "disconnected"
        return "finished"

    def _send(self, model: str, choices: list[dict[str, Any]], **extra: Any) -> None:
        chunk = {
            "id": "fake",
            "object": "chat.completion.chunk",
            "created": int(time.time()),
            "model": model,
            "choices": choices,
            **extra,
        }
        self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())

    def _head(self, status: int, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        """Her isteği yazan varsayılan log kapalı."""


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()  # noqa: S104 (kapsayıcı içi)
