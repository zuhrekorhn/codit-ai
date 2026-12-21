import json
import logging
import sys
from collections.abc import Iterator
from typing import Any

import httpx2
import pytest
from codit_platform.config import LogLevel
from codit_platform.log import HIDDEN, JsonFormatter, RedactSensitiveFields, configure_logging


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# LOG_LEVEL ne olursa olsun WARNING'de duran kütüphaneler.
QUIET = ["httpx2", "httpcore2", "boto3", "botocore", "urllib3"]


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    """configure_logging global ayarı değiştirir. Her testten sonra eski haline döner."""
    names = ["", "uvicorn", "uvicorn.error", "uvicorn.access", *QUIET]
    saved = {
        name: (lg.handlers[:], lg.level, lg.propagate, lg.disabled)
        for name in names
        for lg in [logging.getLogger(name)]
    }
    yield
    for name, (handlers, level, propagate, disabled) in saved.items():
        lg = logging.getLogger(name)
        lg.handlers, lg.propagate, lg.disabled = handlers, propagate, disabled
        lg.setLevel(level)


def _format(**extra: Any) -> dict[str, Any]:
    """Tek bir log satırı üretir ve JSON olarak geri okur."""
    record = logging.makeLogRecord(
        {"name": "chat_service.test", "levelno": logging.INFO, "levelname": "INFO"}
    )
    record.msg = "message.received"
    for key, value in extra.items():
        setattr(record, key, value)
    # configure_logging'deki sırayla: önce gizleme filtresi, sonra JSON biçimi.
    RedactSensitiveFields().filter(record)
    line = JsonFormatter(service="chat").format(record)
    result: dict[str, Any] = json.loads(line)
    return result


def test_satir_tek_bir_json_nesnesidir() -> None:
    entry = _format()

    assert entry["level"] == "info"
    assert entry["service"] == "chat"
    assert entry["logger"] == "chat_service.test"
    assert entry["event"] == "message.received"
    assert entry["time"].endswith("+00:00")


def test_ek_alanlar_satira_eklenir() -> None:
    entry = _format(conversation_id="8f2c", input_tokens=120)

    assert entry["conversation_id"] == "8f2c"
    assert entry["input_tokens"] == 120


@pytest.mark.parametrize("key", ["content", "email", "ip", "password", "token", "title"])
def test_kisisel_veri_alanlari_gizlenir(key: str) -> None:
    entry = _format(**{key: "gizli bilgi"})

    assert entry[key] == HIDDEN


def test_adinda_token_gecen_sayi_alanlari_gizlenmez() -> None:
    entry = _format(output_tokens=50)

    assert entry["output_tokens"] == 50


def test_hata_satirina_hata_izi_eklenir() -> None:
    try:
        raise ValueError("bozuk")
    except ValueError:
        record = logging.makeLogRecord({"msg": "message.failed", "levelname": "ERROR"})
        record.exc_info = sys.exc_info()

    entry = json.loads(JsonFormatter(service="chat").format(record))

    assert "ValueError: bozuk" in entry["exception"]


def test_configure_logging_kok_logger_a_json_yazdirir(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(service="chat", level="INFO")

    logging.getLogger("chat_service.test").info("message.received", extra={"seq": 1})

    entry = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert entry["event"] == "message.received"
    assert entry["seq"] == 1


def test_configure_logging_kisisel_veriyi_gizler(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(service="chat", level="INFO")

    logging.getLogger("chat_service.test").info("user.seen", extra={"email": "a@b.c"})

    entry = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert entry["email"] == HIDDEN


def test_configure_logging_uvicorn_erisim_logunu_kapatir() -> None:
    configure_logging(service="chat", level="INFO")

    assert logging.getLogger("uvicorn.access").disabled


@pytest.mark.anyio
@pytest.mark.parametrize("level", ["DEBUG", "INFO"])
async def test_cagrilan_adresin_sorgusu_log_a_yazilmaz(
    level: LogLevel, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging(service="account", level=level)

    transport = httpx2.MockTransport(lambda _: httpx2.Response(500))
    async with httpx2.AsyncClient(transport=transport) as client:
        await client.get("http://keycloak/users", params={"search": "ayse@ornek.com"})

    assert "ayse" not in capsys.readouterr().err


@pytest.mark.parametrize("name", QUIET)
def test_http_ve_depo_istemcileri_debug_da_da_warning_de_durur(name: str) -> None:
    configure_logging(service="media-jobs", level="DEBUG")

    assert logging.getLogger(name).getEffectiveLevel() == logging.WARNING


def test_istek_disindaki_satirda_iz_alani_yoktur() -> None:
    entry = _format()

    assert "trace_id" not in entry
    assert "span_id" not in entry


def test_uvicorn_un_renk_alani_yazilmaz() -> None:
    entry = _format(color_message="\x1b[36mrenkli\x1b[0m")

    assert "color_message" not in entry
