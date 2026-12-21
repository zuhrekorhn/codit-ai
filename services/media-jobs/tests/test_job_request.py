"""Tekrar gelen createJob isteği var olan işle aynı mı?"""

import uuid
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from media_jobs_service.domain.job import Job, JobRequest, PriceCopy

REQUEST = JobRequest(
    message_id=uuid.uuid4(),
    conversation_id=uuid.uuid4(),
    workspace_id=uuid.uuid4(),
    user_id=uuid.uuid4(),
    model_id=None,
    kind="image",
    options={"aspect": "square", "quality": "low"},
    prompt_bytes=40,
)
JOB = Job(
    id=uuid.uuid4(),
    message_id=REQUEST.message_id,
    conversation_id=REQUEST.conversation_id,
    workspace_id=REQUEST.workspace_id,
    user_id=REQUEST.user_id,
    # Gerçekte kullanılan model. İstekte boştu, varsayılan seçildi.
    model_id=uuid.uuid4(),
    requested_model_id=None,
    kind="image",
    options={"aspect": "square", "quality": "low"},
    gateway_model_name="gorsel-model",
    size="1024x1024",
    width=1024,
    height=1024,
    prompt_bytes=40,
    status="reserved",
    error_code=None,
    reservation_id=uuid.uuid4(),
    max_duration_seconds=300,
    price=PriceCopy("token", 1, 1, None, None, 1, 1, 1, 1),
    file_id=None,
    input_tokens=None,
    output_tokens=None,
    cost=None,
    platform_cost=None,
    cost_notes=(),
    usage_estimated=False,
    created_at=datetime.now(UTC),
    started_at=None,
    finished_at=None,
)


def test_ayni_govde_ayni_istektir() -> None:
    assert REQUEST.matches(JOB)


@pytest.mark.parametrize(
    "change",
    [
        {"conversation_id": uuid.uuid4()},
        {"workspace_id": uuid.uuid4()},
        {"user_id": uuid.uuid4()},
        {"options": {"aspect": "landscape", "quality": "low"}},
        {"prompt_bytes": 41},
        # Varsayılan model sonradan açıkça seçilse de aynı istek sayılmaz.
        {"model_id": JOB.model_id},
    ],
    ids=["sohbet", "çalışma alanı", "kullanıcı", "ayarlar", "bayt", "açık model"],
)
def test_bir_alani_farkli_govde_baska_istektir(change: dict[str, Any]) -> None:
    assert not replace(REQUEST, **change).matches(JOB)


def test_secilen_model_ayni_kimlikle_eslesir() -> None:
    chosen = uuid.uuid4()
    job = replace(JOB, model_id=chosen, requested_model_id=chosen)

    assert replace(REQUEST, model_id=chosen).matches(job)
    assert not REQUEST.matches(job)
