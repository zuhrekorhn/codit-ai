"""RabbitMQ düzeninde her olay kuyruğunun aynı tekrar deneme kurallarını taşıdığını dener.

Kurallar contracts/events/README.md, "İşlenemeyen olaylar" bölümünde yazılı. Bir kuyruğun
policy'si eksik kalırsa hatalı olay beklemeden tekrar denenir ya da hiç ölü mektup
kuyruğuna düşmez. RabbitMQ bunu hata saymaz, bu yüzden ancak böyle bir test yakalar.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from account_service.worker import ALIVE_QUEUE as ACCOUNT_ALIVE
from model_service.worker import ALIVE_QUEUE as MODEL_ALIVE

ROOT = Path(__file__).resolve().parents[2]
DEFINITIONS: dict[str, Any] = json.loads(
    (ROOT / "infra" / "rabbitmq" / "definitions.json").read_text(encoding="utf-8")
)
QUEUES = [q["name"] for q in DEFINITIONS["queues"]]
EVENT_QUEUES = [name for name in QUEUES if not name.endswith((".dlq", ".alive"))]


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
