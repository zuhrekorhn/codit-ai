"""Sahte sağlayıcı: OpenAI gibi konuşur ama yavaş akar, hata verir ya da cevabı yarıda keser.

LiteLLM'in kendi sahte modeli cevabı bir anda döker, akarken kopan bağlantı onunla denenemez.
Bu betik LiteLLM'in arkasında durur (infra/litellm/config.yaml) ve yalnızca geliştirmede açılır.
Ek paket istemez. Log'a yalnızca modelin adını ve sonucu yazar, mesajın içeriğini yazmaz.

    fake-slow   40 saniye boyunca yarım saniyede bir kelime gönderir
    fake-error  hiç başlamadan 503 döner
    fake-cut    birkaç kelimeden sonra bağlantıyı kapatır
    fake-reject isteği içerik kuralı yüzünden 400 ile reddeder
    fake-reject-late  akışı açar, reddi metinden önce akışın içinde bildirir
    fake-silent hiçbir şey göndermeden bekler; aramalı istekte önce cevabın açıldığını söyler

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
    gpt-image-fake-error     500 döner, sağlayıcının kendi hatası gibi
    gpt-image-fake-busy      429 döner, dakikalık görsel sınırı dolmuş gibi
    gpt-image-fake-cut       isteği okur, cevap vermeden bağlantıyı kapatır
    gpt-image-fake-hang      10 dakika bekler; çökme ve süre denemeleri içindir

Görsel isteği gelir gelmez "<model> received" satırı yazılır, sonuç satırı sonra gelir. LiteLLM'in
isteği tekrar edip etmediği bu satırlar sayılarak denetlenir (scripts/litellm_image_check.py).

İçerik denetimi isteği /v1/moderations adresine gelir. Gerçek modelin yerine puanı metnin kendisi
söyler, böylece eşiklerin iki yanı da denenebilir (#368):

    fake-moderation        metinde "skor:0.9" gibi bir ifade varsa o puanı her kategoriye yazar,
                           yoksa bütün kategorilere 0 verir
    fake-moderation-error  503 döner, denetim servisi çökmüş gibi
    fake-moderation-slow   40 saniye bekler, sonra temiz cevap döner
    fake-moderation-short  kategorilerin birini hiç göndermez, sağlayıcı adı değiştirmiş gibi

Kategori adları LiteLLM'in yazımıyla (sexual_minors). LiteLLM bazılarını OpenAI'ın kendi
yazımıyla da (self-harm) ikinci kez gönderiyor, bu betik de öyle yapıyor.
"""

import base64
import json
import re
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
HANG_IMAGE_SECONDS = 600.0
SILENT_SECONDS = 600.0
# Hata gövdeleri OpenAI'ınkiyle aynı biçimde. LiteLLM türü (type) olduğu gibi iletir, red bu
# türden tanınır (#350). Mesaj OpenAI'ın metnine benzer, isteğin metnini taşımaz.
FAIL_BODY = {"message": "this fake always fails"}
REJECTED: dict[str, Any] = {
    "message": "Invalid prompt: your prompt was flagged.",
    "type": "invalid_request_error",
    "param": None,
    "code": "invalid_prompt",
}
IMAGE_FAILURES: dict[str, tuple[int, dict[str, Any]]] = {
    "gpt-image-fake-reject": (
        400,
        {
            "message": "Your request was rejected by the safety system.",
            "type": "image_generation_user_error",
            "param": None,
            "code": "moderation_blocked",
        },
    ),
    "gpt-image-fake-error": (
        500,
        {"message": "The server had an error.", "type": "server_error", "param": None},
    ),
    "gpt-image-fake-busy": (
        429,
        {
            "message": "Rate limit reached for images per minute.",
            "type": "requests",
            "param": None,
            "code": "rate_limit_exceeded",
        },
    ),
}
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
SLOW_MODERATION_SECONDS = 40.0
# omni-moderation-latest'in kategorileri. Model servisi bunları kendi konularına eşler
# (services/model/model_service/adapters/litellm_moderation.py).
MODERATION_CATEGORIES: tuple[str, ...] = (
    "sexual",
    "sexual_minors",
    "harassment",
    "harassment_threatening",
    "hate",
    "hate_threatening",
    "illicit",
    "illicit_violent",
    "self_harm",
    "self_harm_intent",
    "self_harm_instructions",
    "violence",
    "violence_graphic",
)
# LiteLLM bazı kategorileri OpenAI'ın kendi yazımıyla ikinci kez gönderiyor. Model servisinin
# alt çizgili adları seçtiği ancak bunlar da cevapta olunca denenebiliyor.
MODERATION_ALIASES = {"self_harm": "self-harm", "sexual_minors": "sexual/minors"}
# Puanı metinden okuyan ifade. "skor:0.42" yazan bir istek her kategoriye 0,42 verir.
SCORE_IN_TEXT = re.compile(r"skor:([01](?:\.\d+)?)")


def _score_of(request_input: Any) -> float:
    """Puanı metnin içinden okur. Gerçek model yerine isteğin kendisi söylüyor.

    Girdi tek bir metin ya da OpenAI'ın parça listesi olabilir. Görselin baytları okunmaz,
    yalnızca metin parçalarına bakılır.
    """
    if isinstance(request_input, str):
        parts = [request_input]
    else:
        parts = [part.get("text", "") for part in request_input if isinstance(part, dict)]
    found = [SCORE_IN_TEXT.search(text) for text in parts]
    scores = [float(match.group(1)) for match in found if match is not None]
    return max(scores) if scores else 0.0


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
        if self.path.endswith("/moderations"):
            result = self._moderation(body)
        elif self.path.endswith("/images/generations"):
            print(f"{model} received", flush=True)  # noqa: T201
            result = self._image(body)
        elif account in BROKEN_ACCOUNTS:
            result = self._fail(BROKEN_ACCOUNTS[account])
        elif account == "steady":
            time.sleep(STEADY_DELAY_SECONDS)
            result = self._stream(model, words=1)
        elif model == "fake-error":
            result = self._fail(503)
        elif model == "fake-reject":
            result = self._fail(400, REJECTED)
        elif model == "fake-reject-late":
            result = self._reject_late(model)
        elif model == "fake-silent":
            result = self._stay_silent()
        else:
            result = self._stream(model, words=WORDS)
        # Hesapsız adres /v1 ile başlar.
        name = model if account == "v1" else f"{model}/{account}"
        print(f"{name} {result}", flush=True)  # noqa: T201 (betiğin tek log'u bu)

    def _moderation(self, body: dict[str, Any]) -> str:
        """İçerik denetiminin cevabı. Metin log'a yazılmaz, yalnızca puanı yazılır."""
        model = body["model"]
        if model == "fake-moderation-error":
            return self._fail(503)
        if model == "fake-moderation-slow":
            time.sleep(SLOW_MODERATION_SECONDS)
        score = _score_of(body["input"])
        categories = MODERATION_CATEGORIES
        if model == "fake-moderation-short":
            # Sağlayıcı kategoriyi yeniden adlandırmış gibi. Model servisi bunu kesinti sayar.
            categories = tuple(name for name in categories if name != "self_harm")
        answer = {
            "id": "modr-fake",
            "model": model,
            "results": [
                {
                    "flagged": score > 0,
                    "categories": dict.fromkeys(categories, score > 0),
                    "category_scores": {
                        **dict.fromkeys(categories, score),
                        **{
                            alias: score
                            for name, alias in MODERATION_ALIASES.items()
                            if name in categories
                        },
                    },
                }
            ],
        }
        self._head(200, "application/json")
        self.wfile.write(json.dumps(answer).encode())
        return f"scored {score}"

    def _image(self, body: dict[str, Any]) -> str:
        """Görsel isteğinin cevabı. Metin (prompt) okunmaz ve yazılmaz."""
        model = body["model"]
        if model in IMAGE_FAILURES:
            return self._fail(*IMAGE_FAILURES[model])
        if model == "gpt-image-fake-cut":
            # Hiç cevap yazılmadan bağlantı kapanır, LiteLLM'in görsel isteği ortada kalır.
            self.close_connection = True
            return "cut"
        if model == "gpt-image-fake-slow":
            time.sleep(SLOW_IMAGE_SECONDS)
        if model == "gpt-image-fake-hang":
            time.sleep(HANG_IMAGE_SECONDS)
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

    def _fail(self, status: int, error: dict[str, Any] = FAIL_BODY) -> str:
        self._head(status, "application/json")
        self.wfile.write(json.dumps({"error": error}).encode())
        return "failed"

    def _stay_silent(self) -> str:
        """OpenAI aramalı cevapta ilk olayı hemen gönderir, model ondan sonra düşünür."""
        if self.path.endswith("/responses"):
            self._head(200, "text/event-stream")
            self._send_response("response.created", 0)
        time.sleep(SILENT_SECONDS)
        return "silent"

    def _reject_late(self, model: str) -> str:
        self._head(200, "text/event-stream")
        if self.path.endswith("/responses"):
            self._send_response("response.created", 0)
            error = {"code": REJECTED["code"], "message": REJECTED["message"]}
            self._send_response("response.failed", 1, status="failed", error=error)
        else:
            self._send(model, [{"index": 0, "delta": {"role": "assistant", "content": ""}}])
            self.wfile.write(f"data: {json.dumps({'error': REJECTED})}\n\n".encode())
        return "rejected"

    def _send_response(self, kind: str, number: int, **fields: Any) -> None:
        """Aramalı cevabın bir olayı (/v1/responses)."""
        response = {
            "id": "fake",
            "object": "response",
            "created_at": int(time.time()),
            "model": "fake",
            "status": "in_progress",
            "output": [],
            **fields,
        }
        event = {"type": kind, "sequence_number": number, "response": response}
        self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())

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
