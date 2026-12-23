"""Eklenen görseli media-jobs'tan okuyan istemci. media-jobs sahtedir."""

import logging
import uuid

import httpx2
import pytest
from codit_platform.http_client import ServiceClient

from chat_service.adapters.media_jobs_files import HttpAttachedFiles
from chat_service.domain.completion import LoadedImage

pytestmark = pytest.mark.anyio
WORKSPACE, FILE = uuid.uuid4(), uuid.uuid4()


async def _read(answer: httpx2.Response | Exception) -> tuple[LoadedImage | None, set[str]]:
    paths = set()

    def media_jobs(request: httpx2.Request) -> httpx2.Response:
        paths.add(request.url.path)
        if isinstance(answer, Exception):
            raise answer
        return answer

    transport = httpx2.MockTransport(media_jobs)
    async with ServiceClient(
        "media-jobs", "http://media-jobs", transport=transport, retry_base_delay=0
    ) as client:
        return await HttpAttachedFiles(client).read(WORKSPACE, FILE), paths


async def test_gorsel_turuyle_birlikte_okunur() -> None:
    answer = httpx2.Response(200, content=b"gizli", headers={"Content-Type": "image/webp"})

    loaded, paths = await _read(answer)

    assert loaded == LoadedImage("image/webp", b"gizli")
    assert paths == {f"/internal/workspaces/{WORKSPACE}/files/{FILE}/content"}
    assert "gizli" not in repr(loaded)


@pytest.mark.parametrize(
    "answer",
    [
        httpx2.Response(404),
        httpx2.Response(503),
        httpx2.ConnectError("yok"),
        httpx2.Response(200, content=b"x", headers={"Content-Type": "text/html"}),
    ],
    ids=["silinmiş", "depo yok", "servis yok", "görsel değil"],
)
async def test_okunamayan_gorsel_hata_vermez_ve_loga_yazilir(
    answer: httpx2.Response | Exception, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        loaded, _ = await _read(answer)

    assert loaded is None
    assert "media.file_not_read" in caplog.messages
