"""Worker'ın soru setini sorması: gerçek PostgreSQL ve sahte LiteLLM ile."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2
import pytest
from codit_platform.db import create_engine
from fake_provider_keys import InMemoryKeys, InMemoryRests, no_keys
from jsonschema import Draft202012Validator
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from model_service.adapters.eval_queue import SqlEvalQueue
from model_service.adapters.litellm import LiteLLMGateway
from model_service.adapters.tables import eval_answers, eval_runs, metadata, models, outbox
from model_service.application.choose_key import KeyChooser
from model_service.application.run_evals import EvalTimes, RunEvals
from model_service.domain.completion import ProviderError
from model_service.domain.eval_run import EvalSet
from model_service.domain.pricing import TokenPrice, estimate_input_tokens, worst_case_cost
from model_service.domain.provider_key import KeySlot, SavedKey
from model_service.seed import FAKE_MODEL_ID, FAKE_PRICE_ID, seed

pytestmark = pytest.mark.anyio
EVENT = Path(__file__).parents[3] / "contracts/events/model.tried.v1.json"
FAST = EvalTimes(poll=0.02, circuit=0.02, closing=2)
# Örnek modelin fiyatı (seed.py): 20 x 300 + 50 x 1.500.
COST = 81_000
# Örnek modelin verebileceği en uzun cevap (seed.py). Worker'ın 16.000 sınırından kısadır.
FAKE_OUTPUT_LIMIT = 4_096

type Reply = Callable[[int], Awaitable[httpx2.Response]]


def _stream(text: str) -> httpx2.Response:
    usage = {"prompt_tokens": 20, "completion_tokens": 50}
    chunks: list[dict[str, Any]] = [
        {"choices": [{"delta": {"content": text}, "finish_reason": None}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
        {"choices": [], "usage": usage},
    ]
    lines = [f"data: {json.dumps(chunk)}\n\n" for chunk in chunks]
    return httpx2.Response(200, content="".join([*lines, "data: [DONE]\n\n"]).encode())


class FakeModel:
    """Her soruya 42 der. reply değişirse istek numarasına (1'den başlar) göre cevap verir."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.reply: Reply = self._answer

    async def _answer(self, _: int) -> httpx2.Response:
        return _stream("Cevap: 42")

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.sent.append(json.loads(request.content))
        return await self.reply(len(self.sent))


class Sets:
    def __init__(self, count: int) -> None:
        self.questions: tuple[dict[str, Any], ...] = tuple(
            {"id": f"q-{i}", "task_type": "writing", "scoring": "blind", "prompt": f"Soru {i}"}
            for i in range(count)
        )

    def all(self) -> Sequence[EvalSet]:
        return [EvalSet("deneme", "ozet", self.questions)]


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
        await connection.run_sync(seed)
    yield engine
    await engine.dispose()


@pytest.fixture
def model() -> FakeModel:
    return FakeModel()


@pytest.fixture
async def gateway(model: FakeModel) -> AsyncIterator[LiteLLMGateway]:
    gateway = LiteLLMGateway("http://litellm", "yok", transport=httpx2.MockTransport(model))
    yield gateway
    await gateway.aclose()


def _evals(engine: AsyncEngine, gateway: Any, count: int = 3) -> RunEvals:
    return RunEvals(SqlEvalQueue(engine), Sets(count), gateway, no_keys(), times=FAST)


async def _start(engine: AsyncEngine, **changes: Any) -> uuid.UUID:
    run_id = uuid.uuid4()
    values = {
        "id": run_id,
        "eval_set": "deneme",
        "set_digest": "ozet",
        "question_count": 3,
        "model_id": FAKE_MODEL_ID,
        "gateway_model_name": "fake-chat",
        "price_id": FAKE_PRICE_ID,
        "reasoning_effort": "low",
        "system_prompt_version": 1,
        "max_cost": 100 * _worst(),
        "status": "queued",
        "idempotency_key": uuid.uuid4(),
        "request_hash": "x",
        "created_by": uuid.uuid4(),
        **changes,
    }
    async with engine.begin() as connection:
        await connection.execute(insert(eval_runs).values(**values))
    return run_id


def _worst() -> int:
    """Bir sorunun en yüksek tutarı. Bütün sorular aynı uzunlukta."""
    price = TokenPrice(300_000_000, 1_500_000_000, None, None, datetime.now(UTC))
    return worst_case_cost(estimate_input_tokens(["Soru 0"]), FAKE_OUTPUT_LIMIT, [price])


async def _asking(engine: AsyncEngine, run_id: uuid.UUID, *, attempts: int) -> None:
    """Önceki süreç bu soruyu sormuş ve cevap gelmeden ölmüş."""
    async with engine.begin() as connection:
        await connection.execute(
            insert(eval_answers).values(
                run_id=run_id,
                question_id="q-0",
                status="asking",
                attempts=attempts,
                cost=attempts * _worst(),
                asked_at=datetime.now(UTC),
            )
        )


async def _status(engine: AsyncEngine, run_id: uuid.UUID) -> str:
    async with engine.connect() as connection:
        query = select(eval_runs.c.status).where(eval_runs.c.id == run_id)
        return str(await connection.scalar(query))


async def _answers(engine: AsyncEngine) -> dict[str, Any]:
    async with engine.connect() as connection:
        rows = await connection.execute(select(eval_answers))
        return {row.question_id: row for row in rows}


async def _events(engine: AsyncEngine) -> list[dict[str, Any]]:
    """Harcama olayları, sözleşmeye uydukları denetlenerek."""
    schema = json.loads(EVENT.read_text(encoding="utf-8"))["properties"]["payload"]
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    async with engine.connect() as connection:
        payloads = list(await connection.scalars(select(outbox.c.payload)))
    for payload in payloads:
        validator.validate(payload)
        assert payload["purpose"] == "eval"
    return payloads


async def test_butun_sorular_sorulur_puanlanir_ve_harcamasi_yazilir(
    engine: AsyncEngine, model: FakeModel, gateway: LiteLLMGateway
) -> None:
    run_id = await _start(engine)
    sets = Sets(2)
    number: dict[str, Any] = {"id": "n", "task_type": "math", "scoring": "number"}
    sets.questions += ({**number, "prompt": "6 x 7?", "answers": ["42"]},)

    await RunEvals(SqlEvalQueue(engine), sets, gateway, no_keys(), times=FAST).run(
        run_id, asyncio.Event()
    )

    answers = await _answers(engine)
    assert await _status(engine, run_id) == "completed"
    assert {key: row.status for key, row in answers.items()} == dict.fromkeys(
        ("q-0", "q-1", "n"), "answered"
    )
    assert (answers["n"].outcome, answers["q-0"].outcome) == ("correct", None)
    assert {(row.cost, row.attempts, row.output_tokens) for row in answers.values()} == {
        (COST, 1, 50)
    }
    assert [event["cost"] for event in await _events(engine)] == [COST] * 3
    assert {body["reasoning_effort"] for body in model.sent} == {"low"}
    assert all(body["messages"][0]["content"] for body in model.sent)


async def test_yarida_olen_surecin_sorusu_bir_kez_daha_sorulur(
    engine: AsyncEngine, model: FakeModel, gateway: LiteLLMGateway
) -> None:
    run_id = await _start(engine, status="running")
    await _asking(engine, run_id, attempts=1)

    await _evals(engine, gateway).run(run_id, asyncio.Event())

    answer = (await _answers(engine))["q-0"]
    assert (answer.status, answer.attempts) == ("answered", 2)
    # İlk isteğin tutarı bilinmiyor, en yüksek haliyle kalır.
    assert answer.cost == _worst() + COST
    errors = sorted(str(event["error_code"]) for event in await _events(engine))
    assert errors == ["None", "None", "None", "interrupted"]
    assert await _status(engine, run_id) == "completed"


async def test_iki_kez_yarim_kalan_soru_yeniden_sorulmaz(
    engine: AsyncEngine, model: FakeModel, gateway: LiteLLMGateway
) -> None:
    run_id = await _start(engine, status="running")
    await _asking(engine, run_id, attempts=2)

    await _evals(engine, gateway).run(run_id, asyncio.Event())

    answer = (await _answers(engine))["q-0"]
    assert (answer.status, answer.error_code) == ("failed", "interrupted")
    assert len(model.sent) == 2
    assert await _status(engine, run_id) == "completed"


async def test_sinira_gelince_durur(
    engine: AsyncEngine, model: FakeModel, gateway: LiteLLMGateway
) -> None:
    run_id = await _start(engine, max_cost=_worst())

    await _evals(engine, gateway).run(run_id, asyncio.Event())

    assert await _status(engine, run_id) == "budget_reached"
    assert len(model.sent) == 1


async def test_sinir_dolu_gorunurse_yoldaki_cevabi_bekler(
    engine: AsyncEngine, model: FakeModel, gateway: LiteLLMGateway
) -> None:
    # Aynı anda tek soru sığar, ama gerçek tutarlar küçük olduğu için üçü de sorulabilir.
    run_id = await _start(engine, max_cost=_worst() + 2 * COST)

    await _evals(engine, gateway).run(run_id, asyncio.Event())

    assert await _status(engine, run_id) == "completed"
    assert len(model.sent) == 3


async def test_durdurulan_sinav_yeni_soru_sormaz_ve_gelen_cevabi_yazar(
    engine: AsyncEngine, model: FakeModel, gateway: LiteLLMGateway
) -> None:
    run_id = await _start(engine, max_cost=_worst() + 2 * COST)

    async def cancel(_: int) -> httpx2.Response:
        async with engine.begin() as connection:
            await connection.execute(
                update(eval_runs).values(status="cancelled", finished_at=eval_runs.c.created_at)
            )
        return _stream("Cevap")

    model.reply = cancel
    await _evals(engine, gateway).run(run_id, asyncio.Event())

    assert await _status(engine, run_id) == "cancelled"
    assert [row.status for row in (await _answers(engine)).values()] == ["answered"]
    assert len(model.sent) == 1


async def test_iki_worker_ayni_soruyu_iki_kez_sormaz(
    engine: AsyncEngine, model: FakeModel, gateway: LiteLLMGateway
) -> None:
    run_id = await _start(engine)

    async def slow(_: int) -> httpx2.Response:
        await asyncio.sleep(0.2)
        return _stream("Cevap")

    model.reply = slow
    first, second = _evals(engine, gateway), _evals(engine, gateway)
    stop = asyncio.Event()
    await asyncio.gather(first.run(run_id, stop), second.run(run_id, stop))

    assert len(model.sent) == 3
    assert await _status(engine, run_id) == "completed"


async def test_gecici_hata_bir_kez_daha_denenir_kalici_hata_denenmez(
    engine: AsyncEngine, model: FakeModel, gateway: LiteLLMGateway
) -> None:
    run_id = await _start(engine)
    codes = {1: 429, 2: 400}

    async def flaky(number: int) -> httpx2.Response:
        code = codes.get(number)
        return httpx2.Response(code) if code else _stream("Cevap")

    model.reply = flaky
    await _evals(engine, gateway).run(run_id, asyncio.Event())

    rows = (await _answers(engine)).values()
    seen = sorted((row.status, row.attempts, row.error_code or "") for row in rows)
    assert seen == [("answered", 1, ""), ("answered", 2, ""), ("failed", 1, "rejected")]
    assert await _status(engine, run_id) == "completed"


async def test_yanlis_anahtarda_kalan_sorular_sorulmaz(
    engine: AsyncEngine, model: FakeModel, gateway: LiteLLMGateway
) -> None:
    run_id = await _start(engine)

    async def refuse(_: int) -> httpx2.Response:
        return httpx2.Response(401)

    model.reply = refuse
    await _evals(engine, gateway, count=40).run(run_id, asyncio.Event())

    assert await _status(engine, run_id) == "failed"
    assert len(model.sent) < 40
    assert {row.cost for row in (await _answers(engine)).values()} == {0}


async def test_calismayan_anahtardan_sonraki_sinav_siradaki_anahtarla_sorulur(
    engine: AsyncEngine, model: FakeModel, gateway: LiteLLMGateway
) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            update(models).where(models.c.id == FAKE_MODEL_ID).values(provider="openai")
        )
    first, second = (
        (KeySlot("openai", number), SavedKey(uuid.uuid4(), f"Anahtar {number}", None, True))
        for number in (1, 2)
    )
    keys = KeyChooser(InMemoryKeys(first, second), InMemoryRests())
    evals = RunEvals(SqlEvalQueue(engine), Sets(3), gateway, keys, times=FAST)

    async def refuse_first(number: int) -> httpx2.Response:
        is_first = model.sent[number - 1]["model"] == "openai/gpt-7"
        return httpx2.Response(401) if is_first else _stream("Cevap: 42")

    model.reply = refuse_first
    runs = [await _start(engine, gateway_model_name="openai/gpt-7") for _ in range(2)]
    for run_id in runs:
        await evals.run(run_id, asyncio.Event())

    assert [await _status(engine, run_id) for run_id in runs] == ["failed", "completed"]
    assert [body["model"] for body in model.sent[-3:]] == ["openai-2/gpt-7"] * 3
    async with engine.connect() as connection:
        payloads = (await connection.execute(select(outbox.c.payload))).scalars().all()
    paid = [payload["key_costs"] for payload in payloads if payload["cost"]]
    assert paid == [[{"key_id": str(second[1].id), "cost": COST}]] * 3


async def test_saglayici_cokmusse_sinav_butun_payini_harcamaz(
    engine: AsyncEngine, model: FakeModel, gateway: LiteLLMGateway
) -> None:
    run_id = await _start(engine)

    async def broken(_: int) -> httpx2.Response:
        return httpx2.Response(500)

    model.reply = broken
    await _evals(engine, gateway, count=60).run(run_id, asyncio.Event())

    assert await _status(engine, run_id) == "failed"
    # Onuncu hatada yoldaki sorular da biter, yenisi sorulmaz.
    assert 10 <= len(model.sent) < 20


async def test_devre_acikken_soru_harcanmaz(
    engine: AsyncEngine, gateway: LiteLLMGateway, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id = await _start(engine)
    stream = gateway.stream
    refused: list[Any] = []

    async def closed_at_first(*args: Any) -> AsyncIterator[Any]:
        if len(refused) < 3:
            refused.append(args)
            raise ProviderError("circuit_open", "circuit_open", may_be_billed=False)
        async for part in stream(*args):
            yield part

    monkeypatch.setattr(gateway, "stream", closed_at_first)
    await _evals(engine, gateway).run(run_id, asyncio.Event())

    rows = (await _answers(engine)).values()
    assert {(row.status, row.attempts, row.cost) for row in rows} == {("answered", 1, COST)}
    assert len(await _events(engine)) == 3
    assert await _status(engine, run_id) == "completed"


async def test_soru_dosyasi_degistiyse_sinav_baslamaz(
    engine: AsyncEngine, model: FakeModel, gateway: LiteLLMGateway
) -> None:
    run_id = await _start(engine, set_digest="eski")

    await _evals(engine, gateway).run(run_id, asyncio.Event())

    assert await _status(engine, run_id) == "failed"
    assert model.sent == []


async def test_kapanirken_yoldaki_cevap_beklenir_ve_sinav_yarim_kalir(
    engine: AsyncEngine, model: FakeModel, gateway: LiteLLMGateway
) -> None:
    run_id = await _start(engine, max_cost=_worst() + 2 * COST)
    stop = asyncio.Event()

    async def stopping(_: int) -> httpx2.Response:
        stop.set()
        await asyncio.sleep(0.1)
        return _stream("Cevap")

    model.reply = stopping
    await asyncio.wait_for(_evals(engine, gateway).serve(stop), 10)

    assert await _status(engine, run_id) == "running"
    assert [row.status for row in (await _answers(engine)).values()] == ["answered"]
    model.reply = model._answer
    await _evals(engine, gateway).run(run_id, asyncio.Event())
    assert await _status(engine, run_id) == "completed"
    assert len(model.sent) == 3


async def test_bir_sinavin_hatasi_digerini_ve_sureci_durdurmaz(
    engine: AsyncEngine, gateway: LiteLLMGateway
) -> None:
    class Broken(Sets):
        broken = True

        def all(self) -> Sequence[EvalSet]:
            if self.broken:
                self.broken = False
                raise OSError("okunamadı")
            return super().all()

    run_id = await _start(engine)
    evals = RunEvals(SqlEvalQueue(engine), Broken(3), gateway, no_keys(), times=FAST)
    stop = asyncio.Event()
    serving = asyncio.create_task(evals.serve(stop))
    async with asyncio.timeout(10):
        while await _status(engine, run_id) != "completed":
            assert not serving.done()
            await asyncio.sleep(0.05)
    stop.set()
    await asyncio.wait_for(serving, 10)
