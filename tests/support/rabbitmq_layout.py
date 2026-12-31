"""RabbitMQ düzeni ve beklenen yetkiler: hangi servis hangi olayı yayınlar, hangi kuyruğu dinler.

Beklenen yetkiler düzen dosyasından değil, olay şemalarından ve worker'ların kodundan gelir.
"""

import json
from pathlib import Path
from typing import Any

from account_service.worker import ALIVE_QUEUE as ACCOUNT_ALIVE
from billing_service.worker import QUEUE as BILLING_QUEUE
from chat_service.worker import QUEUE as CHAT_QUEUE
from media_jobs_service.worker import QUEUE as MEDIA_JOBS_QUEUE
from model_service.worker import ALIVE_QUEUE as MODEL_ALIVE
from usage_service.worker import QUEUE as USAGE_QUEUE

__all__ = [
    "ACCOUNT_ALIVE",
    "DEFINITIONS",
    "EVENT_QUEUES",
    "EXCHANGES",
    "MODEL_ALIVE",
    "PRODUCERS",
    "QUEUES",
    "SERVICE_QUEUES",
]

ROOT = Path(__file__).resolve().parents[2]
DEFINITIONS: dict[str, Any] = json.loads(
    (ROOT / "infra" / "rabbitmq" / "definitions.json").read_text(encoding="utf-8")
)
QUEUES = [q["name"] for q in DEFINITIONS["queues"]]
EVENT_QUEUES = [name for name in QUEUES if not name.endswith((".dlq", ".alive"))]
EXCHANGES = [e["name"] for e in DEFINITIONS["exchanges"]]

# Her servisin worker'ının dinlediği kuyruk.
SERVICE_QUEUES = {
    "account": ACCOUNT_ALIVE,
    "billing": BILLING_QUEUE,
    "chat": CHAT_QUEUE,
    "media-jobs": MEDIA_JOBS_QUEUE,
    "model": MODEL_ALIVE,
    "usage": USAGE_QUEUE,
}
# Olay türü ve onu yayınlayan servis, sözleşmeden.
PRODUCERS: dict[str, str] = {
    schema["properties"]["event_type"]["const"]: schema["properties"]["producer"]["const"]
    for path in (ROOT / "contracts" / "events").glob("*.v*.json")
    for schema in [json.loads(path.read_text(encoding="utf-8"))]
}
