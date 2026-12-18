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
"""

import json
import time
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


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        """Sağlık kontrolü."""
        self._head(200, "text/plain")

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        model = body["model"]
        account = self.path.split("/")[1]
        if account in BROKEN_ACCOUNTS:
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
