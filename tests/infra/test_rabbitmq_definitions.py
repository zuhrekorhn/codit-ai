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

ROOT = Path(__file__).resolve().parents[2]
DEFINITIONS: dict[str, Any] = json.loads(
    (ROOT / "infra" / "rabbitmq" / "definitions.json").read_text(encoding="utf-8")
)
EVENT_QUEUES = [q["name"] for q in DEFINITIONS["queues"] if not q["name"].endswith(".dlq")]


@pytest.mark.parametrize("queue", EVENT_QUEUES)
def test_kuyrugun_tekrar_deneme_kurali_sozlesmedeki_gibi(queue: str) -> None:
    # RabbitMQ bir kuyruğa yalnızca tek bir policy uygular, birden çoğunu birleştirmez.
    (policy,) = (p for p in DEFINITIONS["policies"] if re.search(p["pattern"], queue))

    assert policy["definition"] == {
        "dead-letter-exchange": "codit.events.dlx",
        "dead-letter-routing-key": queue,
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
