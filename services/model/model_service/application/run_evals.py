"""Sıradaki soru setlerini modele sorar. model-worker içinde çalışır.

Her sınavı tek süreç yürütür. Soru istekten önce yazıldığı için süreç yarıda ölürse harcama
kaybolmaz ve sınav kaldığı yerden sürer.
"""

import asyncio
import contextlib
import logging
import time
import uuid
from collections.abc import Mapping, Sequence
from contextlib import aclosing
from dataclasses import dataclass, replace
from typing import Any, Literal

from model_service.application.choose_key import KeyChooser
from model_service.domain.completion import Finished, ProviderError, TextChunk
from model_service.domain.eval_run import (
    AskedQuestion,
    EvalJob,
    RunStatus,
    find_set,
    is_waiting,
    longest_output,
)
from model_service.domain.eval_scoring import outcome, prompt_for
from model_service.domain.key_choice import KeyRoute
from model_service.domain.message import ChatMessage
from model_service.domain.model_try import FATAL_ERRORS, ModelTry, TryError, try_error
from model_service.domain.pricing import estimate_input_tokens, worst_case_cost
from model_service.ports.eval_queue import EvalQueue, QuestionResult
from model_service.ports.eval_sets import EvalSets
from model_service.ports.model_gateway import ModelGateway

logger = logging.getLogger(__name__)

# Bir sorunun en uzun süresi. Sessiz kalan modeli geçit daha önce keser.
QUESTION_SECONDS = 600.0
# Sağlayıcının hız sınırı kullanıcılarla ortaktır, bu yüzden sınavlar az yer kaplar.
PARALLEL_RUNS = 4
PARALLEL_QUESTIONS = 10
# Üst üste bu kadar soru ücreti belirsiz bir hatayla biterse sınav durur. Sağlayıcı çökmüştür ve
# her hata harcama sınırından en yüksek tutarı düşer.
MAX_FAILURES_IN_ROW = 10


@dataclass(frozen=True)
class EvalTimes:
    """Bekleme süreleri, saniye. Testler kısaltır."""

    poll: float = 5.0
    # Devre açıkken istek gitmez. Devre 30 saniyede yeniden denenir.
    circuit: float = 10.0
    # Kapanırken sorulmuş soruların bitmesi beklenir. compose.yaml'daki stop_grace_period'dan kısa.
    closing: float = 30.0


class RunEvals:
    def __init__(
        self,
        queue: EvalQueue,
        sets: EvalSets,
        gateway: ModelGateway,
        keys: KeyChooser,
        *,
        times: EvalTimes | None = None,
    ) -> None:
        self._queue = queue
        self._sets = sets
        self._gateway = gateway
        self._keys = keys
        self._times = times or EvalTimes()
        self._slots = asyncio.Semaphore(PARALLEL_QUESTIONS)

    async def serve(self, stop: asyncio.Event) -> None:
        """stop işaretlenene kadar yeni sınavlara bakar. Hata verip süreci düşürmez."""
        running: dict[uuid.UUID, asyncio.Task[None]] = {}
        while not stop.is_set():
            try:
                waiting = await self._queue.waiting()
            except Exception as error:
                logger.error("eval.poll_failed", extra={"error": type(error).__name__})
                waiting = []
            running = {run_id: task for run_id, task in running.items() if not task.done()}
            for run_id in waiting:
                if run_id not in running and len(running) < PARALLEL_RUNS:
                    running[run_id] = asyncio.create_task(self._guarded(run_id, stop))
            await _pause(stop, self._times.poll)
        if running:
            _, late = await asyncio.wait(running.values(), timeout=self._times.closing)
            for task in late:
                task.cancel()
            await asyncio.gather(*late, return_exceptions=True)

    async def _guarded(self, run_id: uuid.UUID, stop: asyncio.Event) -> None:
        # Hatada sınav running kalır, sonraki bakışta kaldığı yerden sürer.
        try:
            await self.run(run_id, stop)
        except Exception as error:
            logger.error(
                "eval.run_failed", extra={"run_id": str(run_id), "error": type(error).__name__}
            )

    async def run(self, run_id: uuid.UUID, stop: asyncio.Event) -> None:
        async with self._queue.claim(run_id) as claimed:
            if not claimed:
                return
            job = await self._queue.open(run_id)
            if not job.running:
                return
            eval_set = find_set(self._sets.all(), job.eval_set)
            if eval_set is None or eval_set.digest != job.set_digest:
                logger.error("eval.set_changed", extra={"run_id": str(run_id)})
                await self._queue.finish(run_id, "failed")
                return
            # Bütün sorular aynı anahtarla sorulur. Anahtar çalışmazsa sınav biter, yenisi
            # sıradaki anahtarla başlar.
            key = await self._keys.first(job.model)
            if key is None:
                logger.error("eval.no_key", extra={"run_id": str(run_id)})
                await self._queue.finish(run_id, "failed")
                return
            asker = _Asker(self._gateway, self._keys, key)
            exam = _Exam(self._queue, asker, self._slots, self._times, job, stop)
            await exam.run(eval_set.questions)


@dataclass(frozen=True)
class _Asker:
    """Sınavın bütün sorularının gittiği model yolu ve anahtar."""

    gateway: ModelGateway
    keys: KeyChooser
    key: KeyRoute


class _Exam:
    """Tek sınavın yürütülmesi. Harcamayı bellekte sayar, çünkü sınavı yalnızca bu süreç yürütür."""

    def __init__(
        self,
        queue: EvalQueue,
        asker: _Asker,
        slots: asyncio.Semaphore,
        times: EvalTimes,
        job: EvalJob,
        stop: asyncio.Event,
    ) -> None:
        self._queue = queue
        self._asker = asker
        self._slots = slots
        self._times = times
        self._job = job
        self._stop = stop
        self._output = longest_output(job.longest_answer)
        self._used = 0
        self._in_flight = 0
        self._failures_in_row = 0
        self._changed = asyncio.Condition()
        # Sınavın neden bittiği. Yönetici durdurduysa stopped olur, durum zaten yazılmıştır.
        self._ended: RunStatus | Literal["stopped"] | None = None

    async def run(self, questions: Sequence[Mapping[str, Any]]) -> None:
        while self._ended is None and not self._stop.is_set():
            asked = await self._queue.asked(self._job.id)
            self._used = sum(question.cost for question in asked.values())
            waiting = [item for item in questions if is_waiting(asked.get(item["id"]))]
            if not waiting:
                self._ended = "completed"
                break
            left = iter(waiting)
            async with asyncio.TaskGroup() as tasks:
                for _ in range(min(PARALLEL_QUESTIONS, len(waiting))):
                    tasks.create_task(self._worker(left))
            if self._ended is None and any(is_waiting(q) for q in await self._asked()):
                # Geçici hata alan sorular hemen değil, kısa bir aradan sonra yeniden sorulur.
                await _pause(self._stop, self._times.circuit)
        if self._ended is not None and self._ended != "stopped":
            await self._queue.finish(self._job.id, self._ended)

    async def _asked(self) -> list[AskedQuestion]:
        return list((await self._queue.asked(self._job.id)).values())

    async def _worker(self, left: Any) -> None:
        for question in left:
            worst = worst_case_cost(
                estimate_input_tokens([prompt_for(question)]), self._output, [self._job.price]
            )
            while self._ended is None and not self._stop.is_set():
                async with self._slots:
                    if not await self._reserve(worst):
                        return
                    actual = worst
                    try:
                        sent, actual = await self._ask(question, worst)
                    finally:
                        await self._release(worst, actual)
                if sent:
                    break
                await _pause(self._stop, self._times.circuit)

    async def _reserve(self, worst: int) -> bool:
        """Sorunun en yüksek tutarını ayırır. Yer yoksa yoldaki soruların bitmesini bekler."""
        async with self._changed:
            while self._used + worst > self._job.max_cost:
                if self._in_flight == 0:
                    self._ended = self._ended or "budget_reached"
                    self._changed.notify_all()
                if self._ended is not None:
                    return False
                await self._changed.wait()
            # Beklerken sınav bitmiş ya da süreç kapanmaya başlamış olabilir.
            if self._ended is not None or self._stop.is_set():
                return False
            self._used += worst
            self._in_flight += 1
            return True

    async def _release(self, worst: int, actual: int) -> None:
        async with self._changed:
            self._used += actual - worst
            self._in_flight -= 1
            self._changed.notify_all()

    async def _ask(self, question: Mapping[str, Any], worst: int) -> tuple[bool, int]:
        """İstek gönderildi mi ve ne tuttu. Devre açıksa istek gitmez ve ücret olmaz."""
        job, number = self._job, question["id"]
        if not await self._queue.ask(job.id, number, worst):
            self._ended = "stopped"
            return True, 0
        key = self._asker.key
        attempt = ModelTry(
            uuid.uuid4(), job.model_id, job.reasoning_effort, job.price, key_id=key.key_id
        )
        started = time.monotonic()
        texts: list[str] = []
        first_text_ms: int | None = None
        finished: Finished | None = None
        error: TryError | None = None
        may_be_billed = True
        try:
            async with asyncio.timeout(QUESTION_SECONDS), aclosing(self._stream(question)) as parts:
                async for part in parts:
                    match part:
                        case TextChunk(text):
                            first_text_ms = first_text_ms or _elapsed_ms(started)
                            texts.append(text)
                        case Finished():
                            finished = part
        except TimeoutError:
            error = "timeout"
        except ProviderError as failure:
            if failure.kind == "circuit_open":
                await self._queue.withdraw(job.id, number, worst)
                return False, 0
            await self._asker.keys.failed(key, failure)
            error, may_be_billed = try_error(failure.reason), failure.may_be_billed
        attempt = replace(
            attempt,
            error=error,
            finish_reason=finished.reason if finished else None,
            usage=finished.usage if finished else None,
            may_be_billed=may_be_billed,
            latency_ms=_elapsed_ms(started),
        )
        answer = None if error else "".join(texts)
        # Tutar bilinmiyorsa sınıra en yüksek haliyle yazılır.
        cost = worst if attempt.cost is None else attempt.cost
        graded = None if answer is None else outcome(question, answer)
        result = QuestionResult(attempt, cost, answer, graded, first_text_ms)
        await self._queue.answer(job.id, number, worst, result)
        self._failures_in_row = self._failures_in_row + 1 if attempt.cost is None else 0
        if error in FATAL_ERRORS or self._failures_in_row >= MAX_FAILURES_IN_ROW:
            # Anahtar ya da model adı yanlış ya da sağlayıcı çökmüş. Kalan sorular da hata alırdı.
            self._ended = "failed"
        return True, cost

    def _stream(self, question: Mapping[str, Any]) -> Any:
        return self._asker.gateway.stream(
            self._asker.key.gateway_model_name,
            self._job.prompt,
            [ChatMessage("user", prompt_for(question))],
            self._output,
            self._job.reasoning_effort,
        )


def _elapsed_ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


async def _pause(stop: asyncio.Event, seconds: float) -> None:
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(stop.wait(), seconds)
