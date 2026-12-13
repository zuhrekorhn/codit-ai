"""Ana anahtarın ayarlardan okunması ve veri anahtarını kilitlemesi."""

import base64

import pytest
from pydantic import SecretStr

from chat_service.adapters.env_master_key import EnvMasterKey
from chat_service.ports.master_key import MasterKeyError, WrappedKey

pytestmark = pytest.mark.anyio
OLD = "mk1=" + base64.b64encode(b"a" * 32).decode()
NEW = "mk2=" + base64.b64encode(b"b" * 32).decode()
DATA_KEY = b"d" * 32


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _master(value: str) -> EnvMasterKey:
    return EnvMasterKey(SecretStr(value))


async def test_kilitlenen_anahtar_ayni_ana_anahtarla_acilir() -> None:
    wrapped = await _master(OLD).wrap("dk-1", DATA_KEY)

    assert wrapped.master_key_id == "mk1"
    assert DATA_KEY not in wrapped.ciphertext
    assert await _master(OLD).unwrap("dk-1", wrapped) == DATA_KEY


async def test_ana_anahtar_degisirken_ilki_kilitler_eskisi_acmaya_devam_eder() -> None:
    old_wrapped = await _master(OLD).wrap("dk-1", DATA_KEY)
    both = _master(f"{NEW}, {OLD}")

    assert (await both.wrap("dk-2", DATA_KEY)).master_key_id == "mk2"
    assert await both.unwrap("dk-1", old_wrapped) == DATA_KEY


async def test_baska_veri_anahtarinin_kilidi_acilmaz() -> None:
    wrapped = await _master(OLD).wrap("dk-1", DATA_KEY)

    with pytest.raises(MasterKeyError, match="dk-2"):
        await _master(OLD).unwrap("dk-2", wrapped)


async def test_yanlis_ya_da_eksik_ana_anahtar_acmaz() -> None:
    wrapped = await _master(OLD).wrap("dk-1", DATA_KEY)

    with pytest.raises(MasterKeyError, match="mk1"):
        await _master(NEW).unwrap("dk-1", wrapped)
    with pytest.raises(MasterKeyError, match="açılmıyor"):
        await _master(NEW).unwrap("dk-1", WrappedKey("mk2", wrapped.ciphertext))


@pytest.mark.parametrize(
    "value",
    [
        "",
        "degistir",
        "mk1=degistir",
        "mk1=" + base64.b64encode(b"a" * 16).decode(),
        OLD.removeprefix("mk1="),
        f"{OLD},{OLD}",
        f"{OLD},",
    ],
)
def test_bozuk_ayar_degeri_gostermeden_reddedilir(value: str) -> None:
    with pytest.raises(MasterKeyError) as error:
        _master(value)

    assert base64.b64encode(b"a" * 16).decode()[:10] not in str(error.value)
