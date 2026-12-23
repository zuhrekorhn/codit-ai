"""Cevabı istekten bağımsız üreten arka plan görevleri (ADR 0011)."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import aclosing
from dataclasses import dataclass, replace

from chat_service.application.answer_stream import AnswerStream
from chat_service.application.cancel_answer import CancellationWatch
from chat_service.application.load_images import LoadImages
from chat_service.domain.completion import (
    AnswerDone,
    AnswerFailed,
    AnswerSpending,
    CompletionRequest,
    FailureCode,
    TextChunk,
)
from chat_service.ports.answers import AnswerRepository, StorageUnavailableError
from chat_service.ports.model_service import ModelService, SpendingUnavailableError

logger = logging.getLogger(__name__)


class TooManyAnswersError(Exception):
    """Bu süreç daha fazla cevap üretemez. Yeni istek 503 alır."""


@dataclass(frozen=True)
class ProducerLimits:
    """Süreler saniyedir."""

    max_answers: int = 200
    # Görselli cevap bunların içindedir. Görseller cevap bitene kadar bellekte durur ve bir cevap
    # en fazla yaklaşık 75 MB tutar, bu yüzden sayısı ayrıca sınırlıdır.
    max_image_answers: int = 20
    # Yavaş izleyici bu kadar parça geride kalınca bırakılır.
    max_waiting_events: int = 1000
    # model cevabı 5 dakikada kendisi keser. Bu sınır model susmazsa devreye girer. Bekçi görev
    # 7 dakikada geldiği için ondan kısa olmalı.
    answer_timeout: float = 330.0
    # Tek bir yazma denemesi. Bağlanan ama cevap vermeyen veritabanı da ulaşılamıyor sayılır.
    write_timeout: float = 5.0
    save_timeout: float = 30.0
    save_retry_delay: float = 1.0
    # Bilinmeyen harcama model'e en fazla bu kadar sorulur. Kullanıcı hatayı bundan sonra görür.
    spending_timeout: float = 5.0
    spending_poll: float = 0.5
    # Durdurulması istenen cevaplara bu aralıkla bakılır.
    cancel_poll: float = 1.0
    # Kapanış: önce cevapların bitmesi beklenir, sonra yarıda kalanların kaydedilmesi.
    shutdown_grace: float = 30.0
    shutdown_save: float = 5.0
    # shutdown_save'in içindedir, harcama kapanışta en fazla bu kadar sorulur.
    shutdown_spending: float = 2.0
    shutdown_cancel: float = 1.0


class Slot:
    """Üretilecek tek bir cevap için ayrılan yer."""

    def __init__(self, release: Callable[[], None]) -> None:
        self._release: Callable[[], None] | None = release

    def release(self) -> None:
        """Yeri geri verir. İkinci çağrı bir şey yapmaz."""
        release, self._release = self._release, None
        if release is not None:
            release()


class _Producer:
    """Tek bir cevabı üretir ve sonucunu kaydeder."""

    def __init__(
        self,
        model: ModelService,
        answers: AnswerRepository,
        load_images: LoadImages,
        limits: ProducerLimits,
        request: CompletionRequest,
    ) -> None:
        self._model = model
        self._answers = answers
        self._load_images = load_images
        self._limits = limits
        self._request = request
        self._text: list[str] = []
        self._streaming = False
        self._result: AnswerDone | AnswerFailed | None = None
        self._timeout: asyncio.Timeout | None = None
        self._asking: asyncio.Timeout | None = None
        self._interrupted = False
        # İstek model'e gitmiş olabilir. Gitmediyse harcama kesin sıfırdır.
        self._requested = False
        self.stream = AnswerStream(limits.max_waiting_events)

    def interrupt(self) -> None:
        """Üretmeyi keser. Cevap interrupted olarak kaydedilir. Kaydetme başladıysa dokunmaz."""
        self._interrupted = True
        if self._timeout is not None and not self._timeout.expired():
            self._timeout.reschedule(asyncio.get_running_loop().time())
        if self._asking is not None and not self._asking.expired():
            soon = asyncio.get_running_loop().time() + self._limits.shutdown_spending
            self._asking.reschedule(min(soon, self._asking.when() or soon))

    async def run(self) -> None:
        try:
            result = await self._with_spending(await self._generate())
            if await self._save(result):
                self.stream.publish(result)
        except Exception:
            # Arka plandaki görevin hatasını kimse görmez. Mesajı yine de kapatmak gerekir.
            logger.exception("answer.unexpected_error", extra=self._log_extra())
            await self._close_after_error()
        finally:
            self.stream.close()

    async def _generate(self) -> AnswerDone | AnswerFailed:
        if self._interrupted:
            return self._failed("interrupted")
        try:
            async with asyncio.timeout(self._limits.answer_timeout) as self._timeout:
                await self._read_model()
        except Exception as error:
            if self._result is not None:
                # Sonuç geldi, yalnızca bağlantı düzgün kapanmadı. Biten cevap atılmaz.
                logger.warning("answer.stream_not_closed", extra=self._log_extra())
            elif isinstance(error, TimeoutError) and self._expired():
                return self._failed("interrupted" if self._interrupted else "timeout")
            else:
                raise
        finally:
            self._timeout = None
        if self._result is None:
            raise RuntimeError("model istemcisi sonuç vermeden bitti")
        return self._result

    def _expired(self) -> bool:
        """Süre dolmadan gelen TimeoutError bizim sınırımız değildir, beklenmeyen hatadır."""
        return self._timeout is not None and self._timeout.expired()

    async def _read_model(self) -> None:
        request = await self._with_images()
        self._requested = True
        async with aclosing(self._model.complete(request)) as events:
            async for event in events:
                if isinstance(event, AnswerDone | AnswerFailed):
                    self._result = event
                    return
                if not self._streaming:
                    # Cevap metinle de aramayla da başlayabilir.
                    self._streaming = True
                    await self._start_streaming()
                if isinstance(event, TextChunk):
                    self._text.append(event.text)
                self.stream.publish(event)

    async def _with_images(self) -> CompletionRequest:
        request = self._request
        if request.workspace_id is None or not request.has_images:
            return request
        images = await self._load_images(request.workspace_id, request.messages)
        return replace(request, images=images)

    async def _start_streaming(self) -> None:
        try:
            await self._attempt(self._answers.start_streaming(self._request.answer_id))
        except StorageUnavailableError:
            # Yalnızca ara durumdur, cevabı durdurmaz. Sonuç birazdan yine yazılacak.
            logger.warning("answer.streaming_not_saved", extra=self._log_extra())

    async def _save(self, result: AnswerDone | AnswerFailed) -> bool:
        """Sonucu yazar. Yazılamadıysa ya da cevabı başkası kapattıysa False döner."""
        try:
            async with asyncio.timeout(self._limits.save_timeout) as timeout:
                while True:
                    try:
                        return await self._attempt(self._write(result))
                    except StorageUnavailableError:
                        logger.warning("answer.save_retried", extra=self._log_extra())
                        await asyncio.sleep(self._limits.save_retry_delay)
        except TimeoutError:
            if not timeout.expired():
                raise
            # Mesajı bekçi görev kapatacak.
            logger.error("answer.not_saved", extra=self._log_extra())
            return False

    async def _attempt[T](self, write: Awaitable[T]) -> T:
        try:
            async with asyncio.timeout(self._limits.write_timeout) as timeout:
                return await write
        except TimeoutError as error:
            if not timeout.expired():
                raise
            raise StorageUnavailableError("timeout") from error

    def _write(self, result: AnswerDone | AnswerFailed) -> Awaitable[bool]:
        if isinstance(result, AnswerFailed):
            return self._answers.fail(self._request.answer_id, result)
        return self._answers.complete(self._request.answer_id, result, "".join(self._text))

    async def _close_after_error(self) -> None:
        try:
            result = await self._with_spending(self._failed("interrupted"))
            if await self._save(result):
                self.stream.publish(result)
        except Exception:
            logger.exception("answer.not_saved", extra=self._log_extra())

    def _failed(self, code: FailureCode) -> AnswerFailed:
        failed = AnswerFailed.without_usage if self._requested else AnswerFailed.not_charged
        return failed(self._request.selection.primary_model_id, code)

    async def _with_spending(self, result: AnswerDone | AnswerFailed) -> AnswerDone | AnswerFailed:
        """Harcaması bilinmeyen hatayı model'deki kayıtla tamamlar. Öğrenemezse aynen döner."""
        if isinstance(result, AnswerDone) or not result.spending_unknown:
            return result
        try:
            spending = await self._ask_spending()
        except Exception:
            # Harcama öğrenilemese de mesaj kapanmalı.
            logger.exception("answer.spending_failed", extra=self._log_extra())
            spending = None
        if spending is None:
            logger.warning("answer.spending_unknown", extra=self._log_extra())
            return result
        return result.with_spending(spending)

    async def _ask_spending(self) -> AnswerSpending | None:
        """Cevap hâlâ üretiliyorsa durdurur ve bitmesini bekler. Süre dolarsa son tahmini döner."""
        limits = self._limits
        limit = limits.shutdown_spending if self._interrupted else limits.spending_timeout
        estimate = None
        try:
            async with asyncio.timeout(limit) as self._asking:
                while True:
                    try:
                        spending = await self._model.spending(self._request.answer_id)
                    except SpendingUnavailableError:
                        pass
                    else:
                        if spending is None or not spending.running:
                            return spending
                        if estimate is None:
                            estimate = spending
                            await self._model.cancel(self._request.answer_id)
                        estimate = spending
                    await asyncio.sleep(limits.spending_poll)
        except TimeoutError:
            if self._asking is None or not self._asking.expired():
                raise
            return estimate
        finally:
            self._asking = None

    def _log_extra(self) -> dict[str, str]:
        return {"message_id": str(self._request.answer_id)}


class AnswerProducers:
    """Süreçteki bütün üreticiler. Uygulama açılırken bir kez kurulur."""

    def __init__(
        self,
        model: ModelService,
        answers: AnswerRepository,
        load_images: LoadImages,
        limits: ProducerLimits,
    ) -> None:
        self._model = model
        self._answers = answers
        self._load_images = load_images
        self._limits = limits
        self._slots = 0
        self._image_slots = 0
        self._running: dict[asyncio.Task[None], _Producer] = {}
        self._cancellations = CancellationWatch(
            model,
            answers,
            poll_seconds=limits.cancel_poll,
            query_timeout=limits.write_timeout,
        )

    def acquire(self, *, has_images: bool = False) -> Slot:
        """Krediye dokunmadan önce çağrılır. Yer yoksa TooManyAnswersError verir."""
        is_full = self._slots >= self._limits.max_answers
        if is_full or (has_images and self._image_slots >= self._limits.max_image_answers):
            raise TooManyAnswersError
        self._slots += 1
        self._image_slots += has_images

        def release() -> None:
            self._slots -= 1
            self._image_slots -= has_images

        return Slot(release)

    def start(self, slot: Slot, request: CompletionRequest) -> AnswerStream:
        """Üreticiyi başlatır ve hemen döner. Yeri cevap bitince üretici geri verir."""
        producer = _Producer(self._model, self._answers, self._load_images, self._limits, request)
        task = asyncio.create_task(producer.run(), name=f"answer-{request.answer_id}")
        # Sözlük görevi canlı da tutar. asyncio göreve yalnızca zayıf referans tutar.
        self._running[task] = producer
        self._cancellations.add(request.answer_id)

        def finished(task: asyncio.Task[None]) -> None:
            del self._running[task]
            self._cancellations.remove(request.answer_id)
            slot.release()

        task.add_done_callback(finished)
        return producer.stream

    async def shutdown(self) -> None:
        """Akan cevapları bekler. Yetişmeyenler interrupted olarak kaydedilir."""
        if self._running:
            await self._finish_running()
        await self._cancellations.close(self._limits.shutdown_cancel)

    async def _finish_running(self) -> None:
        _, late = await asyncio.wait(self._running, timeout=self._limits.shutdown_grace)
        for task in late:
            if producer := self._running.get(task):
                producer.interrupt()
        if late:
            logger.warning("answer.interrupted_by_shutdown", extra={"count": len(late)})
            _, unsaved = await asyncio.wait(late, timeout=self._limits.shutdown_save)
            for task in unsaved:
                task.cancel()
            if unsaved:
                # psycopg iptal edilen sorguyu bırakmak için 10 saniye daha bekleyebilir. Sonsuza
                # kadar beklenirse Docker'ın 70 saniyesi aşılır. Bu mesajları bekçi görev kapatır.
                await asyncio.wait(unsaved, timeout=self._limits.shutdown_cancel)
