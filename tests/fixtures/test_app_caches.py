"""Kök conftest'teki _clear_app_caches: test bitince eski uygulama bellekte kalmaz.

İki test sırayla koşar. Birincisi closure bağımlılığı olan bir uygulama kurar ve bir istek
gönderir. İkincisi o uygulamanın tuttuğu nesnenin silindiğini görür. Temizlik çalışmazsa
FastAPI'nin önbelleği closure'ı, closure da nesneyi tutar ve ikinci test düşer.
"""

import gc
import weakref
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from httpx2 import ASGITransport, AsyncClient

pytestmark = pytest.mark.anyio


class _Heavy:
    """Bir uygulamanın tuttuğu engine ya da istemcinin yerine."""


_left: list[weakref.ref[_Heavy]] = []


def _app(heavy: _Heavy) -> FastAPI:
    async def dependency() -> _Heavy:
        return heavy

    app = FastAPI()

    @app.get("/")
    async def read(value: Annotated[_Heavy, Depends(dependency)]) -> dict[str, bool]:
        return {"ok": value is heavy}

    return app


async def test_uygulama_closure_bagimliligiyla_istek_karsilar() -> None:
    heavy = _Heavy()
    _left.append(weakref.ref(heavy))
    async with AsyncClient(transport=ASGITransport(_app(heavy)), base_url="http://app") as client:
        response = await client.get("/")
    assert response.json() == {"ok": True}


def test_onceki_testin_uygulamasi_bellekte_kalmaz() -> None:
    assert _left, "önceki test koşmadı"
    gc.collect()
    assert _left[0]() is None
