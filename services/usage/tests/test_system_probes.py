"""Parçalara sorulan sorular: cevaplar doğru okunuyor mu, susan parça ötekileri bekletiyor mu?"""

import asyncio
import logging
import time
from collections.abc import Callable

import httpx2
import pytest

from usage_service.adapters.system_probes import HttpSystemProbes, ProbeUrls
from usage_service.domain.system_health import Answers, Outbox, QueueCounts, ServiceReport

pytestmark = pytest.mark.anyio

URLS = ProbeUrls(
    services={"chat": "http://chat", "usage": "http://usage"},
    rabbitmq="http://rabbitmq",
    litellm="http://litellm",
    keycloak="http://keycloak",
)
OUTBOX = {"waiting": 2, "held": 1, "oldest_delay_seconds": 7}
# RabbitMQ 4.4'ün ölçüm ucundan alınan biçim.
METRICS = """# TYPE rabbitmq_detailed_queue_messages gauge
rabbitmq_detailed_queue_messages_ready{vhost="/",queue="chat.events"} 9
rabbitmq_detailed_queue_messages{vhost="/",queue="chat.events"} 3
rabbitmq_detailed_queue_messages{vhost="/",queue="yarim.events"} 5
rabbitmq_detailed_queue_consumers{vhost="/",queue="chat.events"} 1
"""

type Handler = Callable[[httpx2.Request], httpx2.Response]
FINE: dict[str, Handler] = {
    "chat": lambda _: httpx2.Response(
        200, json={"database": "ok", "redis": "ok", "publishes_events": True, "outbox": OUTBOX}
    ),
    "usage": lambda _: httpx2.Response(
        200, json={"database": "ok", "redis": None, "publishes_events": False, "outbox": None}
    ),
    "rabbitmq": lambda _: httpx2.Response(200, text=METRICS),
    "litellm": lambda _: httpx2.Response(200, json={"status": "healthy", "db": "connected"}),
    "keycloak": lambda _: httpx2.Response(200, json={"status": "UP"}),
}


class _Silent(httpx2.AsyncBaseTransport):
    """Verilen parça bağlantıyı açar ama hiç cevap vermez, ötekiler olağan cevabını verir."""

    def __init__(self, silent: str, handlers: dict[str, Handler]) -> None:
        self._silent = silent
        self._others = httpx2.MockTransport(lambda request: handlers[request.url.host](request))

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.host == self._silent:
            await asyncio.Event().wait()
        return await self._others.handle_async_request(request)


async def _ask(silent: str = "", **changed: Handler) -> Answers:
    probes = HttpSystemProbes(URLS, timeout_seconds=0.3, transport=_Silent(silent, FINE | changed))
    try:
        return await probes.ask_all()
    finally:
        await probes.aclose()


def _refuse(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ConnectError("http://gizli-adres kapalı", request=request)


async def test_cevaplar_okunur() -> None:
    answers = await _ask()

    assert answers.services == {
        "chat": ServiceReport("ok", "ok", Outbox(waiting=2, held=1, oldest_delay_seconds=7)),
        "usage": ServiceReport("ok", "unknown", None),
    }
    # Bir sayısı eksik olan kuyruk 0 sayılmaz, hiç yazılmaz.
    assert answers.queues == {"chat.events": QueueCounts(messages=3, consumers=1)}
    assert (answers.litellm, answers.keycloak) == ("ok", "ok")


async def test_susan_servis_otekileri_bekletmez() -> None:
    started = time.monotonic()
    answers = await _ask(silent="chat")

    assert time.monotonic() - started < 2
    assert answers.services["chat"] is None
    assert answers.services["usage"] is not None


async def test_baglanilamayan_parcalar_hata_firlatmaz(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        answers = await _ask(usage=_refuse, rabbitmq=_refuse, litellm=_refuse, keycloak=_refuse)

    assert answers.services["usage"] is None
    assert answers.queues is None
    assert (answers.litellm, answers.keycloak) == ("unreachable", "unreachable")
    assert "gizli-adres" not in str([record.__dict__ for record in caplog.records])


@pytest.mark.parametrize(
    "answer",
    [httpx2.Response(500), httpx2.Response(200, text="<html>"), httpx2.Response(200, json=[])],
    ids=["500", "json_degil", "beklenmeyen_govde"],
)
async def test_bozuk_cevap_veren_parca_sorunludur(answer: httpx2.Response) -> None:
    def broken(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(answer.status_code, content=answer.content)

    answers = await _ask(chat=broken, litellm=broken, keycloak=broken)

    assert answers.services["chat"] == ServiceReport()
    assert (answers.litellm, answers.keycloak) == ("degraded", "degraded")


async def test_veritabanina_baglanamayan_litellm_sorunludur() -> None:
    answers = await _ask(
        litellm=lambda _: httpx2.Response(200, json={"status": "healthy", "db": "Not connected"})
    )

    assert answers.litellm == "degraded"
