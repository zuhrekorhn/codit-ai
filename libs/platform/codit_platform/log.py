"""Servislerin ortak log düzeni: her satır tek bir JSON nesnesidir.

Kullanım:

    logger = logging.getLogger(__name__)
    logger.info("message.received", extra={"conversation_id": conversation_id})

İlk argüman sabit bir olay adıdır. Değişken bilgiler extra ile alan olarak verilir.
Log'a mesaj içeriği ve kişisel veri yazılmaz (CONTRIBUTING, Kişisel veri).
Yalnızca kimlikler ve sayılar yazılır.
"""

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from opentelemetry import trace

from codit_platform.config import LogLevel

HIDDEN = "[gizlendi]"

# Bu adları taşıyan alanların değeri yazılmadan önce gizlenir. Asıl kural bu alanları
# hiç yazmamaktır, liste yalnızca yanlışlıkla yazılanı yakalar. Ad tam eşleşmelidir:
# "input_tokens" gibi sayı alanları gizlenmez.
SENSITIVE_KEYS = frozenset(
    {
        "api_key",
        "authorization",
        "credential_values",
        "content",
        "email",
        "ip",
        "ip_address",
        # Görsel sağlayıcıları metni değiştirip geri verebilir (revised_prompt) ya da ayrıca
        # "olmasın" metni isteyebilir (negative_prompt). İkisi de kullanıcının metnidir.
        "negative_prompt",
        "password",
        "phone",
        "prompt",
        "revised_prompt",
        "secret",
        "text",
        "title",
        "token",
    }
)

# LogRecord'un kendi alanları. Bunların dışındaki alanlar extra ile gelmiştir.
# color_message: uvicorn'un renkli terminal için eklediği alan, JSON'da işe yaramaz.
_RECORD_FIELDS = frozenset(vars(logging.makeLogRecord({}))) | {
    "message",
    "asctime",
    "color_message",
}


class RedactSensitiveFields(logging.Filter):
    """Kişisel veri taşıyabilecek alanları, satır hiçbir yere yazılmadan önce gizler.

    Her handler'a takılır. Log satırı hem terminale (JSON) hem Loki'ye (OTLP) gider.
    Gizleme formatter'da olsaydı OTLP yolu onu atlardı, çünkü o yol formatter kullanmaz.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        for key in list(vars(record)):
            if key not in _RECORD_FIELDS and key.lower() in SENSITIVE_KEYS:
                setattr(record, key, HIDDEN)
        # uvicorn'un renkli terminal için eklediği alan hiçbir yerde işe yaramaz.
        record.__dict__.pop("color_message", None)
        return True


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str) -> None:
        super().__init__()
        self._service = service

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, tz=UTC).isoformat(
                timespec="milliseconds"
            ),
            "level": record.levelname.lower(),
            "service": self._service,
            "logger": record.name,
            "event": record.getMessage(),
        }
        for key, value in vars(record).items():
            if key not in _RECORD_FIELDS:
                entry[key] = value
        # İstek içinde yazılan satır, isteğin izinin kimliğini taşır. Grafana'da bir
        # izden o isteğin log satırlarına bu alanla geçilir.
        span = trace.get_current_span().get_span_context()
        if span.is_valid:
            entry["trace_id"] = format(span.trace_id, "032x")
            entry["span_id"] = format(span.span_id, "016x")
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        # default=str: UUID ve tarih gibi JSON'un tanımadığı değerler yazıya çevrilir.
        return json.dumps(entry, ensure_ascii=False, default=str)


def configure_logging(service: str, level: LogLevel) -> None:
    """Bütün log satırlarını standart hata çıkışına JSON olarak yazdırır.

    Servisin main.py dosyası açılışta bir kez çağırır.
    """
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter(service=service))
    handler.addFilter(RedactSensitiveFields())

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)

    # uvicorn kendi satırlarını kendi biçimiyle yazar. Onları da kök logger'a,
    # yani JSON biçimine yönlendiriyorum.
    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True

    # uvicorn'un erişim satırı istemcinin IP adresini taşır. IP kişisel veridir,
    # bu satırı kapatıyorum. İstek kayıtları gateway'de (Traefik) tutulur.
    logging.getLogger("uvicorn.access").disabled = True

    # HTTP istemcisi her isteğin adresini sorgusuyla birlikte yazar, DEBUG'da başlıkları da.
    # Keycloak'ta kullanıcı ararken sorguda e-posta olur. İsteğin yolu zaten izde durur.
    # boto3 de DEBUG'da imzalı isteğin başlıklarını yazar (ADR 0016).
    for name in ("httpx2", "httpcore2", "boto3", "botocore", "urllib3"):
        logging.getLogger(name).setLevel(logging.WARNING)
