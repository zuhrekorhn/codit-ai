"""model'in içerik denetimine giden istek (#368). Ağ MockTransport ile taklit edilir."""

import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from codit_platform.http_client import ServiceClient

from chat_service.adapters.moderation import ModelModeration
from chat_service.domain.moderation import ALLOWED, UNAVAILABLE, ModerationVerdict

pytestmark = pytest.mark.anyio
Handler = Callable[[httpx2.Request], httpx2.Response]
TOPICS = ["sexual", "child_sexual", "violence", "self_harm", "hate"]


async def _check(handler: Handler, text: str = "Soru") -> ModerationVerdict:
    transport = httpx2.MockTransport(handler)
    async with ServiceClient("model", "http://model", transport=transport) as client:
        return await ModelModeration(client).check(text)


def _answer(**fields: Any) -> Handler:
    body = {"is_allowed": True, "checked_topics": TOPICS, **fields}
    return lambda _: httpx2.Response(200, json=body)


async def test_serbest_istek_gecer() -> None:
    assert await _check(_answer()) == ALLOWED


async def test_engellenen_istegin_konusu_doner() -> None:
    verdict = await _check(_answer(is_allowed=False, topic="hate"))

    assert verdict == ModerationVerdict(is_allowed=False, topic="hate", is_unavailable=False)
    assert verdict.error_code == "content_blocked"


async def test_kendine_zarar_konusu_ayri_kod_verir() -> None:
    verdict = await _check(_answer(is_allowed=False, topic="self_harm"))

    assert verdict.error_code == "content_blocked_self_harm"


async def test_bakilan_konu_yoksa_kesinti_sayilir() -> None:
    """Boş liste "serbest" değil "bakılamadı" demek, ikisi ancak bu alandan ayrılıyor."""
    assert await _check(_answer(checked_topics=[])) == UNAVAILABLE


@pytest.mark.parametrize("status", [422, 500, 503])
async def test_hata_veren_cevapta_metin_gecer(status: int) -> None:
    assert await _check(lambda _: httpx2.Response(status)) == UNAVAILABLE


async def test_bozuk_cevapta_metin_gecer() -> None:
    assert await _check(lambda _: httpx2.Response(200, json={"foo": 1})) == UNAVAILABLE


async def test_istek_metni_ve_kanali_tasir() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        return httpx2.Response(200, json={"is_allowed": True, "checked_topics": TOPICS})

    await _check(handler, text="Merhaba")

    # Eklenen görsel buradan gitmiyor: dosyası media-jobs'ta, onu checkFiles denetliyor.
    assert sent == [{"channel": "text", "text": "Merhaba"}]


async def test_tekrar_denenmez() -> None:
    """Kullanıcı cevabını bekliyor ve kesintide metin zaten geçiyor."""
    calls = 0

    def handler(_: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        return httpx2.Response(503)

    await _check(handler)

    assert calls == 1
