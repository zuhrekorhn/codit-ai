"""Ortak hata biçimi: bütün servisler hatayı Problem Details (RFC 9457) olarak döner.

Kurallar contracts/openapi/README.md, 1. bölümde. Kullanıcıya gösterilecek metin buradan
gitmez, arayüz onu code'a göre kendisi seçer.

Kullanım (servisin main.py dosyasında bir kez):

    add_problem_handlers(app)

Sonra api/ katmanında bir hata şöyle dönülür:

    raise ProblemError(404, "not_found")

type ve title, code'dan türetilir. Böylece aynı hata her serviste aynı adı taşır.
"""

import logging
from collections.abc import Mapping, Sequence
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from codit_platform.http_client import ServiceUnavailableError
from codit_platform.telemetry import current_trace_id

logger = logging.getLogger(__name__)

# FastAPI'nin kendi fırlattığı hataların (ör. olmayan adres) kodları. Listede olmayan bir
# durum HTTP'deki standart adını alır (405 için method_not_allowed).
_STATUS_CODES = {
    400: "bad_request",
    401: "unauthenticated",
    500: "internal_error",
}

# Pydantic'in hata türlerinin sözleşmedeki karşılığı. Listede olmayanlar "invalid" olur.
_FIELD_CODES = {
    "missing": "required",
    "string_too_long": "too_long",
    "too_long": "too_long",
    "string_too_short": "too_short",
    "too_short": "too_short",
}

# İz hiç açılmamışsa (izlemesi kapalı bir uç) trace_id yine de bir değer taşımalı.
_NO_TRACE = "0" * 32


class ProblemError(Exception):
    """Sözleşmede tanımlı bir hata. İşleyici onu Problem Details cevabına çevirir.

    detail geliştirici içindir, İngilizce yazılır. İçine mesaj içeriği ya da kişisel veri
    konmaz. extra, sözleşmenin o hataya eklediği alanlardır (ör. 409'daki message_id).
    """

    def __init__(
        self,
        status: int,
        code: str,
        *,
        detail: str | None = None,
        extra: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.detail = detail
        self.extra = dict(extra or {})
        self.headers = dict(headers or {})


def _response(error: ProblemError) -> JSONResponse:
    body: dict[str, Any] = {
        # Ek alanlar önce yazılır, standart alanların üzerine yazamazlar.
        **error.extra,
        "type": f"/problems/{error.code.replace('_', '-')}",
        "title": error.code.replace("_", " ").capitalize(),
        "status": error.status,
        "code": error.code,
        "trace_id": current_trace_id() or _NO_TRACE,
    }
    if error.detail is not None:
        body["detail"] = error.detail
    return JSONResponse(
        body,
        status_code=error.status,
        headers=error.headers,
        media_type="application/problem+json",
    )


def _field_path(location: Sequence[int | str]) -> str:
    """("body", "items", 2, "name") → "items[2].name". İlk parça alanın yeridir, yazılmaz."""
    path = ""
    for part in location[1:]:
        if isinstance(part, int):
            path += f"[{part}]"
        else:
            path += f".{part}" if path else part
    return path or str(location[0])


def _field_code(error_type: str) -> str:
    if error_type.endswith(("_parsing", "_type")):
        return "invalid_format"
    return _FIELD_CODES.get(error_type, "invalid")


async def _on_problem(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, ProblemError)  # noqa: S101 (FastAPI yalnızca bu türü yollar)
    return _response(error)


async def _on_validation_error(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)  # noqa: S101
    errors = error.errors()
    if any(item["type"] == "json_invalid" for item in errors):
        return _response(ProblemError(400, "bad_request"))
    # Yalnızca alanın yolu ve kod yazılır. Pydantic'in metni ve girdisi kullanıcının
    # gönderdiği değeri taşıyabilir.
    fields = [
        {"field": _field_path(item["loc"]), "code": _field_code(item["type"])} for item in errors
    ]
    return _response(ProblemError(422, "validation_failed", extra={"errors": fields}))


async def _on_http_exception(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, HTTPException)  # noqa: S101
    code = _STATUS_CODES.get(error.status_code)
    if code is None:
        code = HTTPStatus(error.status_code).name.lower()
    return _response(ProblemError(error.status_code, code, headers=error.headers))


async def _on_service_unavailable(_: Request, error: Exception) -> JSONResponse:
    # Hangi servisin cevap vermediği iç ayrıntıdır. http_client onu log'a yazdı.
    return _response(ProblemError(503, "service_unavailable"))


async def _on_unhandled(_: Request, error: Exception) -> JSONResponse:
    # uvicorn aynı hatayı bir kez daha yazar, ama isteğin izi bittikten sonra. Grafana'da
    # trace_id ile aranınca bulunan satır budur.
    logger.error("request.unhandled_error", exc_info=error)
    return _response(ProblemError(500, "internal_error"))


def add_problem_handlers(app: FastAPI) -> None:
    """Uygulamanın bütün hata cevaplarını ortak biçime çevirir."""
    app.add_exception_handler(ProblemError, _on_problem)
    app.add_exception_handler(RequestValidationError, _on_validation_error)
    app.add_exception_handler(HTTPException, _on_http_exception)
    app.add_exception_handler(ServiceUnavailableError, _on_service_unavailable)
    app.add_exception_handler(Exception, _on_unhandled)
