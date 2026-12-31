"""RabbitMQ düzenindeki kuyruk kurallarını ve servis kullanıcılarının izinlerini dener.

Kurallar contracts/events/README.md, "İşlenemeyen olaylar" bölümünde yazılı. Bir kuyruğun
policy'si eksik kalırsa hatalı olay beklemeden tekrar denenir ya da hiç ölü mektup
kuyruğuna düşmez. RabbitMQ bunu hata saymaz, bu yüzden ancak böyle bir test yakalar.

İzinlerin beklenen hali olay şemalarından ve worker'ların kodundan gelir. Şemada olayı kimin
yayınladığı yazıyor (producer), worker'da da hangi kuyruğu dinlediği. İzinlerin gerçek
RabbitMQ'da işlediğini test_rabbitmq_users.py dener.
"""

import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import yaml
from codit_platform.consumer import EVENT_PRODUCERS
from rabbitmq_layout import (
    ACCOUNT_ALIVE,
    DEFINITIONS,
    EVENT_QUEUES,
    EXCHANGES,
    MODEL_ALIVE,
    PRODUCERS,
    QUEUES,
    SERVICE_QUEUES,
)

PERMISSIONS = {p["user"]: p for p in DEFINITIONS["permissions"]}
TOPIC_PERMISSIONS = {p["user"]: p for p in DEFINITIONS["topic_permissions"]}


def _allowed(pattern: str, names: list[str]) -> set[str]:
    """RabbitMQ gibi: desen adın bir yerinde bulunursa izin vardır."""
    return {name for name in names if re.search(pattern, name)}


@pytest.mark.parametrize("queue", EVENT_QUEUES)
def test_kuyrugun_tekrar_deneme_kurali_sozlesmedeki_gibi(queue: str) -> None:
    # RabbitMQ bir kuyruğa yalnızca tek bir policy uygular, birden çoğunu birleştirmez.
    (policy,) = (p for p in DEFINITIONS["policies"] if re.search(p["pattern"], queue))

    assert policy["definition"] == {
        "dead-letter-exchange": "codit.events.dlx",
        "dead-letter-routing-key": queue,
        # Olay, ölü mektup kuyruğu onu aldığını onaylayana kadar asıl kuyrukta kalır. overflow
        # olmazsa RabbitMQ bunu sessizce yok sayar ve taşırken olayı kaybedebilir.
        "dead-letter-strategy": "at-least-once",
        "overflow": "reject-publish",
        "delivery-limit": 4,
        # failed: yalnızca reject ile dönen olay bekler. Kapanışta nack ile bırakılan beklemez.
        "delayed-retry-type": "failed",
        "delayed-retry-min": 15_000,
        "delayed-retry-max": 60_000,
    }


@pytest.mark.parametrize("queue", EVENT_QUEUES)
def test_kuyrugun_olu_mektuplari_kendi_dlqsuna_gider(queue: str) -> None:
    targets = [
        b["destination"]
        for b in DEFINITIONS["bindings"]
        if b["source"] == "codit.events.dlx" and b["routing_key"] == queue
    ]

    assert targets == [f"{queue}.dlq"]


def test_kuyruk_dinlemeyen_worker_larin_alive_kuyrugu_var() -> None:
    # Adları worker'ların kodu ve usage'ın sistem sağlığı ucu da kullanır (ADR 0023).
    alive = {name for name in QUEUES if name.endswith(".alive")}

    assert alive == {ACCOUNT_ALIVE, MODEL_ALIVE}


def test_alive_kuyruguna_olay_gitmez() -> None:
    assert not [b for b in DEFINITIONS["bindings"] if b["destination"].endswith(".alive")]


def test_her_servisin_tek_bir_izin_satiri_var() -> None:
    assert sorted(p["user"] for p in DEFINITIONS["permissions"]) == sorted(SERVICE_QUEUES)
    # Parola repoya girmez. Kullanıcıları setup.sh açar, düzen dosyası yalnızca izin verir.
    assert "users" not in DEFINITIONS


@pytest.mark.parametrize("service", SERVICE_QUEUES)
def test_servis_yalnizca_kendi_kuyrugunu_okur(service: str) -> None:
    permission = PERMISSIONS[service]
    others = [f"{SERVICE_QUEUES[service]}.x", f"x.{SERVICE_QUEUES[service]}", *EXCHANGES]

    assert _allowed(permission["read"], [*QUEUES, *others]) == {SERVICE_QUEUES[service]}
    # Kuyruk ve exchange açamaz, silemez.
    assert _allowed(permission["configure"], [*QUEUES, *others, "yeni"]) == set()


@pytest.mark.parametrize("service", SERVICE_QUEUES)
def test_servis_yalnizca_kendi_olay_turlerini_gonderir(service: str) -> None:
    own = {event for event, producer in PRODUCERS.items() if producer == service}
    # amq.default, kuyruğa adıyla doğrudan mesaj bırakılan exchange'dir.
    targets = [*EXCHANGES, *QUEUES, "amq.default", "amq.topic", "codit.events.x"]

    writable = _allowed(PERMISSIONS[service]["write"], targets)

    assert writable == ({"codit.events"} if own else set())
    if not own:
        return
    # Olay türü izni hiç yazılmamış kullanıcı her türü gönderebilir.
    topic = TOPIC_PERMISSIONS[service]
    near = [change for e in own for change in (f"{e}.x", f"x.{e}", e.replace(".", "x"))]
    assert topic["exchange"] == "codit.events"
    assert _allowed(topic["write"], [*PRODUCERS, *near]) == own
    assert _allowed(topic["read"], list(PRODUCERS)) == set()


def test_tuketicinin_bildigi_yayinlayanlar_sozlesmedeki_gibi() -> None:
    # Eksik kalan türün olayları işlenmez, yanlış yazılan tür başka bir servise açılır.
    assert EVENT_PRODUCERS == PRODUCERS


def test_her_worker_kendi_kullanicisiyla_baglanir() -> None:
    compose = Path(__file__).resolve().parents[2] / "compose.yaml"
    parts = yaml.safe_load(compose.read_text(encoding="utf-8"))["services"]
    settings = {name: part.get("environment") or {} for name, part in parts.items()}
    urls = {name: env["RABBITMQ_URL"] for name, env in settings.items() if "RABBITMQ_URL" in env}

    assert {name: urlsplit(url).username for name, url in urls.items()} == {
        f"{service}-worker": service for service in SERVICE_QUEUES
    }
    for name, url in urls.items():
        service = name.removesuffix("-worker").upper().replace("-", "_")
        assert urlsplit(url).password == f"${{{service}_RABBITMQ_PASSWORD}}"
    # Her şeyi yapabilen codit'in parolasını yalnızca RabbitMQ ve kurulum adımı alır.
    admin = {name for name, env in settings.items() if "${RABBITMQ_PASSWORD" in str(env)}
    assert admin == {"rabbitmq", "rabbitmq-setup"}
