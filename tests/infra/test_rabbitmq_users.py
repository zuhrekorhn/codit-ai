"""Servis kullanıcılarını açan betiği ve izinleri geçici bir RabbitMQ'da dener.

Betik ve düzen dosyası compose'daki gibi bağlanır. Konteyner test bitince silinir.
Beklenen yetkiler olay şemalarından ve worker'ların kodundan gelir (rabbitmq_layout.py).
"""

import asyncio
import json
import os
import secrets
import subprocess
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import aio_pika
import pytest
import yaml
from aio_pika.abc import AbstractChannel, AbstractConnection, AbstractIncomingMessage
from aio_pika.exceptions import ProbableAuthenticationError
from aiormq.exceptions import ChannelAccessRefused, ChannelPreconditionFailed
from codit_platform.consumer import Event, processed_events_table, run_consumer
from codit_platform.db import NAMING_CONVENTION, create_engine
from codit_platform.outbox import outbox_table, write_event
from codit_platform.outbox_relay import run_relay
from codit_platform.worker_alive import run_alive
from rabbitmq_layout import PRODUCERS, QUEUES, SERVICE_QUEUES
from sqlalchemy import MetaData, select
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
SETUP = COMPOSE["services"]["rabbitmq-setup"]


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


def _docker(
    *args: str, check: bool = True, timeout: float = 60
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 (argümanlar bu dosyadan gelir)
        ["docker", *args],  # noqa: S607 (docker PATH'ten bulunur)
        capture_output=True,
        encoding="utf-8",
        timeout=timeout,
        check=check,
    )


def _password(service: str) -> str:
    """Compose'daki ayarın adı, testte parolanın kendisidir. Başındaki - bilerek var."""
    return f"-{service.upper().replace('-', '_')}_RABBITMQ_PASSWORD"


def _setup(container: str, **changes: str) -> None:
    """Compose'un verdiği değişkenlerle betiği çalıştırır. Biri compose'da unutulursa düşer."""
    variables = {key: f"-{key}" for key in SETUP["environment"]} | changes
    env = [f"--env={key}={value}" for key, value in variables.items()]
    result = _docker("exec", *env, container, *SETUP["command"], check=False)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.fixture(scope="module")
def container() -> Iterator[str]:
    name = f"test-rabbitmq-{secrets.token_hex(4)}"
    volumes = [
        f"--volume={ROOT / source}:{target}:ro"
        for source, target, _ in (volume.rsplit(":", 2) for volume in SETUP["volumes"])
    ]
    try:
        _docker("version")
    except (OSError, subprocess.SubprocessError):
        if os.environ.get("CI"):
            raise
        pytest.skip("docker çalışmıyor")
    try:
        _docker(
            "run", "--detach", "--name", name, "--hostname", "rabbitmq", "--memory", "700m",
            "--env=RABBITMQ_DEFAULT_USER=codit",
            "--env=RABBITMQ_DEFAULT_PASS=-RABBITMQADMIN_PASSWORD",
            "--publish", "127.0.0.1::5672", *volumes, SETUP["image"],
            timeout=300,  # CI'da imaj önce indirilir
        )  # fmt: skip
        deadline = time.monotonic() + 60
        while "Server startup complete" not in _docker("logs", name).stdout:
            assert time.monotonic() < deadline, _docker("logs", name).stdout[-2000:]
            time.sleep(0.5)
        _setup(name)
        yield name
    finally:
        _docker("rm", "--force", "--volumes", name, check=False)


def _url(container: str, user: str, password: str) -> str:
    address = _docker("port", container, "5672/tcp").stdout.split()[0]
    return f"amqp://{user}:{password}@{address}/"


@pytest.fixture(params=sorted(SERVICE_QUEUES))
async def service(
    request: pytest.FixtureRequest, container: str
) -> AsyncIterator[tuple[str, AbstractConnection]]:
    name = request.param
    connection = await aio_pika.connect(_url(container, name, _password(name)))
    async with connection:
        yield name, connection


async def _publish(channel: AbstractChannel, exchange: str, routing_key: str) -> None:
    target = (
        await channel.get_exchange(exchange, ensure=False) if exchange else channel.default_exchange
    )
    await target.publish(aio_pika.Message(b"{}"), routing_key, timeout=10)


async def _refused(connection: AbstractConnection, exchange: str, routing_key: str) -> bool:
    # RabbitMQ reddederken kanalı kapatır, her deneme kendi kanalını açar.
    channel = await connection.channel()
    try:
        await _publish(channel, exchange, routing_key)
    except ChannelAccessRefused:
        return True
    return False


async def test_servis_yalnizca_kendi_olaylarini_gonderir(
    service: tuple[str, AbstractConnection],
) -> None:
    name, connection = service

    sent = {event for event in PRODUCERS if not await _refused(connection, "codit.events", event)}

    assert sent == {event for event, producer in PRODUCERS.items() if producer == name}


async def test_servis_baska_yoldan_kuyruga_mesaj_birakamaz(
    service: tuple[str, AbstractConnection],
) -> None:
    _, connection = service

    for queue in QUEUES:
        assert await _refused(connection, "", queue)
        assert await _refused(connection, "codit.events.dlx", queue)


async def test_servis_yalnizca_kendi_kuyrugunu_dinler(
    service: tuple[str, AbstractConnection],
) -> None:
    name, connection = service
    readable = set()

    async def ignore(message: AbstractIncomingMessage) -> None: ...

    for queue in QUEUES:
        channel = await connection.channel()
        try:
            await (await channel.get_queue(queue, ensure=True)).consume(ignore)
        except ChannelAccessRefused:
            continue
        readable.add(queue)

    assert readable == {SERVICE_QUEUES[name]}


async def test_servis_kuyrugunu_baska_olaya_baglayamaz(
    service: tuple[str, AbstractConnection],
) -> None:
    name, connection = service
    channel = await connection.channel()
    queue = await channel.get_queue(SERVICE_QUEUES[name], ensure=False)

    with pytest.raises(ChannelAccessRefused):
        await queue.bind("codit.events", routing_key="user.#")


def test_servis_yonetim_ekranina_giremez(container: str) -> None:
    def login(user: str, password: str) -> int:
        command = ("rabbitmqadmin", f"--username={user}", f"--password={password}", "list", "users")
        return _docker("exec", container, *command, check=False).returncode

    assert login("codit", "-RABBITMQADMIN_PASSWORD") == 0
    assert login("chat", _password("chat")) != 0


async def test_betik_tekrar_calisinca_parolayi_yeniler(container: str) -> None:
    _setup(container, USAGE_RABBITMQ_PASSWORD="yeni")

    with pytest.raises(ProbableAuthenticationError):
        await aio_pika.connect(_url(container, "usage", _password("usage")))
    connection = await aio_pika.connect(_url(container, "usage", "yeni"))
    async with connection:
        channel = await connection.channel()
        await channel.get_queue(SERVICE_QUEUES["usage"], ensure=True)
    _setup(container)


async def test_yetkisiz_olay_relay_in_diger_olaylarini_durdurmaz(
    container: str, empty_database_url: str
) -> None:
    # model'in giden kutusunda ona ait olmayan bir tür var. Kendi olayları yine gider.
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    outbox = outbox_table(metadata)
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    async with AsyncSession(engine) as session, session.begin():
        for event_type in ("model.tried", "user.deleted", "model.tried"):
            await write_event(session, outbox, event_type=event_type, event_version=1, payload={})
    waiting = select(outbox.c.event_type).where(outbox.c.published_at.is_(None))
    stop = asyncio.Event()
    url = _url(container, "model", _password("model"))
    relay = asyncio.create_task(run_relay(engine, outbox, producer="model", url=url, stop=stop))

    async with asyncio.timeout(20):
        while True:
            async with AsyncSession(engine) as session:
                left = list((await session.execute(waiting)).scalars())
            if "model.tried" not in left:
                break
            await asyncio.sleep(0.2)
    stop.set()
    await asyncio.wait_for(relay, 10)
    await engine.dispose()

    assert left == ["user.deleted"]


async def test_baska_servisin_olayini_taklit_eden_olay_islenmez(
    container: str, empty_database_url: str
) -> None:
    # RabbitMQ yalnızca etikete bakar, model kendi etiketiyle her içeriği gönderebilir.
    # Hesabın silindiğini söyleyen gerçek olay account'tan, taklidi model'den geliyor.
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    outbox, processed = outbox_table(metadata), processed_events_table(metadata)
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    async with AsyncSession(engine) as session, session.begin():
        await write_event(session, outbox, event_type="user.deleted", event_version=1, payload={})
    forged = {
        "event_id": str(uuid.uuid4()),
        "event_type": "user.deleted",
        "event_version": 1,
        "occurred_at": "2026-12-31T00:00:00Z",
        "producer": "account",
        "trace_id": "0" * 31 + "1",
        "payload": {},
    }
    async with await aio_pika.connect(_url(container, "model", _password("model"))) as model:
        channel = await model.channel()
        exchange = await channel.get_exchange("codit.events", ensure=False)
        message = aio_pika.Message(json.dumps(forged).encode(), user_id="model")
        await exchange.publish(message, "model.tried", timeout=10)
        # Adını account diye yazarsa RabbitMQ olayı almaz.
        message.user_id = "account"
        with pytest.raises(ChannelPreconditionFailed):
            await exchange.publish(message, "model.tried", timeout=10)

    handled: list[str] = []
    done = asyncio.Event()

    async def delete_account(session: AsyncSession, event: Event) -> None:
        handled.append(str(event.event_id))
        done.set()

    stop = asyncio.Event()
    account, usage = (_url(container, name, _password(name)) for name in ("account", "usage"))
    async with asyncio.timeout(30), asyncio.TaskGroup() as tasks:
        tasks.create_task(run_relay(engine, outbox, producer="account", url=account, stop=stop))
        tasks.create_task(run_alive(queue=SERVICE_QUEUES["account"], url=account, stop=stop))
        tasks.create_task(
            run_consumer(
                engine,
                processed,
                queue=SERVICE_QUEUES["usage"],
                url=usage,
                handlers={("user.deleted", 1): delete_account},
                stop=stop,
            )
        )
        await _wait_in_dead_letters(container, "usage.events.dlq", forged["event_id"])
        await done.wait()
        stop.set()
    async with AsyncSession(engine) as session:
        real = str(await session.scalar(select(outbox.c.id)))
    await engine.dispose()

    assert handled == [real]


async def _wait_in_dead_letters(container: str, queue: str, event_id: object) -> None:
    """Olay ölü mektup kuyruğuna düşene kadar bekler. Kuyruğu yalnızca codit okuyabilir."""
    url = _url(container, "codit", "-RABBITMQADMIN_PASSWORD")
    async with await aio_pika.connect(url) as connection:
        source = await (await connection.channel()).get_queue(queue, ensure=False)
        while True:
            message = await source.get(no_ack=True, fail=False)
            if message is None:
                await asyncio.sleep(0.1)
            elif json.loads(message.body).get("event_id") == event_id:
                return
