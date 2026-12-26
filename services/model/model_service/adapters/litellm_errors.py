"""LiteLLM'in bildirdiği hatanın türü. Türe göre yedeğe geçilir ya da geçilmez.

Burada okunan metinler kullanıcının mesajını taşıyabilir. Log'a ve hataya yazılmazlar.
"""

import asyncio
from typing import Any

import httpx2

from model_service.domain.completion import ProviderError, ProviderErrorKind

# LiteLLM bu başlığı isteği bir sağlayıcıya yolladıysa gönderir.
DEPLOYMENT_HEADER = "x-litellm-model-id"
BODY_TIMEOUT_SECONDS = 5.0

# Durum kodunun hata türü. Burada olmayan 4xx kodları "rejected", 5xx kodları "transient" olur.
_STATUS_KINDS: dict[int, ProviderErrorKind] = {
    401: "key_rejected",
    402: "key_rejected",
    403: "model_refused",
    404: "model_refused",
    # LiteLLM sağlayıcıyı beklerken süresi dolunca 408 döner.
    408: "interrupted",
    429: "transient",
    504: "interrupted",
}

# Sağlayıcının isteği işlemeden reddettiği kodlar. Diğerlerinde ücret alınmış olabilir.
_UNBILLED_STATUSES = frozenset({400, 401, 402, 403, 404, 405, 409, 413, 415, 422, 429})

# Akışın içinde gelen ve içerikle ilgisi olmayan hata kodları. Tanımadığım bir kodu red sayarım:
# yanılırsam bir cevap kaybolur, tersinde reddedilen içerik başka bir firmaya giderdi.
_NOT_ABOUT_CONTENT = frozenset(
    {
        "server_error",
        "internal_server_error",
        "service_unavailable",
        "overloaded_error",
        "rate_limit_exceeded",
        "insufficient_quota",
        "timeout",
        "vector_store_timeout",
    }
)


async def response_error(response: httpx2.Response, model: str) -> ProviderError:
    """Akışa hiç başlamayan cevabın hatası."""
    status = response.status_code
    not_sent = status == 400 and DEPLOYMENT_HEADER not in response.headers
    if not_sent and is_unknown_model(await _body(response), model):
        return ProviderError("unknown_model", "model_refused", may_be_billed=False)
    kind = _status_kind(status)
    return ProviderError(str(status), kind, may_be_billed=status not in _UNBILLED_STATUSES)


def is_unknown_model(body: str, model: str) -> bool:
    """LiteLLM ayarında olmayan bir ad için de 400 dönüyor ve isteği kimseye yollamıyor.

    Metin LiteLLM'in kendisinindir. Sürüm değişince scripts/litellm_errors_check.py ile
    yeniden denenir. Metin değişmişse hata red sayılır, içerik yine başka modele gitmez.
    """
    return f"You passed in model={model}. There are no healthy deployments for this model" in body


async def _body(response: httpx2.Response) -> str:
    try:
        async with asyncio.timeout(BODY_TIMEOUT_SECONDS):
            return (await response.aread()).decode(errors="replace")
    except (httpx2.TransportError, TimeoutError):
        # Nedeni okunamayan 400 red sayılır.
        return ""


def stream_error(error: Any) -> ProviderError:
    """Akış açıldıktan sonra gelen hata."""
    if _is_rejection(_code(error)):
        return ProviderError("stream_rejected", "rejected")
    return ProviderError("stream_error", "interrupted")


def _code(error: Any) -> str:
    """LiteLLM kendi code alanına HTTP kodunu yazar, sağlayıcınınkini yanındaki alanda taşır."""
    if not isinstance(error, dict):
        return ""
    original = error.get("provider_specific_fields")
    code = original.get("code") if isinstance(original, dict) else None
    return str(code or error.get("code") or "").lower()


def _is_rejection(code: str) -> bool:
    if code.isdecimal():
        return _status_kind(int(code)) == "rejected"
    return code != "" and code not in _NOT_ABOUT_CONTENT


def _status_kind(status: int) -> ProviderErrorKind:
    return _STATUS_KINDS.get(status, "rejected" if 400 <= status < 500 else "transient")
