"""Başlamış bir işin görselini üretip sonucunu yazan arka plan görevi (SCHEMA.md, "İşin
kapanması").

Sonucun sınıfı, ne zaman belli olduğuna göre seçilir. Görsel gelmeden önceki hatalar rejected,
provider_error, timeout ya da interrupted olur. Görsel geldikten sonraki her hata save_failed
olur, çünkü sağlayıcı ücreti almıştır. Sağlayıcının 200 ile verdiği ama okunamayan cevap da
save_failed'dir. Tutarlar domain/amounts.py'de.

İstek metni yalnızca bu görevin belleğinde durur. Log'a işin kimliği ve hatanın türü yazılır,
hatanın mesajı yazılmaz.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from media_jobs_service.domain.amounts import NO_USAGE, Usage, amounts
from media_jobs_service.domain.image_file import (
    MAX_FILE_BYTES,
    content_type_of,
    object_key,
    png_dimensions,
)
from media_jobs_service.domain.job import ErrorCode, Job
from media_jobs_service.ports.file_cipher import FileCipher
from media_jobs_service.ports.file_store import FileStore
from media_jobs_service.ports.image_provider import (
    ImageInterruptedError,
    ImageKeyRefusedError,
    ImageProvider,
    ImageProviderError,
    ImageRejectedError,
    ImageRequest,
    ImageResult,
    ImageTimedOutError,
    ImageUnreadableError,
)
from media_jobs_service.ports.job_results import JobResults, NewFile, ResultRejectedError
from media_jobs_service.ports.key_faults import KeyFaults
from media_jobs_service.ports.unavailable import UnavailableError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GeneratorLimits:
    """Süreler saniyedir."""

    max_running: int = 10
    # İşin son tarihi başlangıçtan bu kadar sonradır. Rezervin süresi 300 saniye
    # (domain/job.py), süpürme 360 saniyede gelir (application/sweeps.py).
    deadline: float = 280.0
    # OpenAI'ın görsel için yazdığı üst sınır, pay yok. Kesilen istek sağlayıcıda sürüp
    # ücretlendiği için kısaltılmaz (#354).
    provider_timeout: float = 180.0
    # Sağlayıcıdan sonra kayda kalan süre: depo, veritabanı ve pay.
    save_budget: float = 75.0
    # Bir depo çağrısının en kötü süresi, adapters/s3_file_store.py'deki STORAGE_WORST_SECONDS.
    storage_worst: float = 39.0
    # Tek bir veritabanı denemesi ve depodan sonra veritabanına kalması gereken süre.
    db_attempt: float = 5.0
    db_reserve: float = 10.0
    retry_delay: float = 1.0
    # Silerken depoda yer bu kadar beklenir.
    delete_wait: float = 2.0
    # Kapanış: sağlayıcıyı bekleyen görsellere bu kadar süre tanınır (medyan görsel ~10 sn),
    # sonra kesilirler. Kayıtlar ardından bu kadar beklenir, sonra görevler iptal edilir.
    # shutdown_save, pencerenin son anında gelen görselin yazılmasına ve kaydına yeter
    # (storage_worst + db_reserve, test_time_budget.py).
    shutdown_provider: float = 15.0
    shutdown_save: float = 50.0
    shutdown_cancel: float = 1.0


@dataclass(frozen=True)
class GenerationParts:
    provider: ImageProvider
    results: JobResults
    store: FileStore
    cipher: FileCipher
    key_faults: KeyFaults


class ImageGeneration:
    """Tek bir işin görseli. run() hiçbir zaman hata fırlatmaz, iptal hariç."""

    def __init__(
        self, parts: GenerationParts, limits: GeneratorLimits, job: Job, prompt: str
    ) -> None:
        if job.file_id is None:
            raise ValueError("Başlamış işin dosya kimliği olmalı")
        self._parts = parts
        self._limits = limits
        self._job = job
        self._prompt = prompt
        self._file_id = job.file_id
        self._key = object_key(job.workspace_id, job.file_id)
        self._deadline = asyncio.get_running_loop().time() + limits.deadline
        self._timeout: asyncio.Timeout | None = None
        self._interrupted = False
        self._result: ImageResult | None = None
        # Okunamayan cevabın token sayıları. Görsel yok ama ücret alınmıştır.
        self._unreadable = NO_USAGE
        # Sağlayıcı anahtarı reddettiyse döndüğü durum kodu.
        self._key_refused: int | None = None
        # Depoya yazma denendiyse nesne var olabilir.
        self._stored = False
        # Sağlayıcı aşaması bitti (görsel geldi, hata ya da hiç çağrılmadı). Kapanış bunu bekler.
        self.provider_done = asyncio.Event()

    def interrupt(self, until: float) -> None:
        """Sağlayıcıyı bekliyorsa keser, iş interrupted olarak kapanır. Kayda başlandıysa
        dokunmaz. Bundan sonraki her yazma until'e kadar biter."""
        self._interrupted = True
        self._deadline = min(self._deadline, until)
        if self._timeout is not None and not self._timeout.expired():
            self._timeout.reschedule(asyncio.get_running_loop().time())

    async def run(self) -> None:
        try:
            await self._run()
        except Exception as error:
            # Arka plandaki görevin hatasını kimse görmez. İş yine de hemen kapanmalı.
            logger.error("media.unexpected_error", extra=self._extra(error=type(error).__name__))
            try:
                if self._result is None:
                    await self._close("interrupted")
                else:
                    await self._close("save_failed", self._usage())
            except Exception as again:
                logger.error("media.not_saved", extra=self._extra(error=type(again).__name__))

    async def _run(self) -> None:
        generated = await self._generate()
        if not isinstance(generated, ImageResult):
            await self._close(generated, self._unreadable)
            await self._report_key()
            return
        self._result = generated
        file = await self._store_file(generated.data)
        if file is None:
            await self._close("save_failed", self._usage())
            return
        await self._complete(file)

    async def _generate(self) -> ImageResult | ErrorCode:
        try:
            return await self._call_provider()
        finally:
            self.provider_done.set()

    async def _call_provider(self) -> ImageResult | ErrorCode:
        if self._interrupted:
            return "interrupted"
        loop = asyncio.get_running_loop()
        job = self._job
        request = ImageRequest(
            job.gateway_model_name,
            self._prompt,
            job.size,
            job.options["quality"],
            job.width,
            job.height,
        )
        end = min(
            loop.time() + self._limits.provider_timeout,
            self._deadline - self._limits.save_budget,
        )
        try:
            async with asyncio.timeout_at(end) as self._timeout:
                return await self._parts.provider.generate(request)
        except ImageRejectedError:
            return "rejected"
        except ImageKeyRefusedError as error:
            self._key_refused = error.status
            return "provider_error"
        except ImageProviderError:
            return "provider_error"
        except ImageTimedOutError:
            return "timeout"
        except ImageInterruptedError:
            return "interrupted"
        except ImageUnreadableError as error:
            logger.warning("media.unreadable_answer", extra=self._extra())
            self._unreadable = Usage(error.input_tokens, error.output_tokens)
            return "save_failed"
        except TimeoutError:
            if self._timeout is None or not self._timeout.expired():
                raise
            return "interrupted" if self._interrupted else "timeout"
        finally:
            self._timeout = None

    async def _report_key(self) -> None:
        """Bu iş kapandı, tekrar edilmez. Haber sonraki görseller içindir."""
        job = self._job
        if self._key_refused is None or job.key_id is None:
            return
        await self._parts.key_faults.report(job.key_id, job.gateway_model_name, self._key_refused)

    async def _store_file(self, data: bytes) -> NewFile | None:
        """Dosyayı şifreleyip depoya yazar. Yazamazsa None."""
        content_type = content_type_of(data)
        if content_type is None:
            logger.warning("media.unknown_file_type", extra=self._extra())
            return None
        if len(data) > MAX_FILE_BYTES:
            logger.warning("media.file_too_large", extra=self._extra(size_bytes=len(data)))
            return None
        width, height = self._job.width, self._job.height
        # Yalnızca PNG'nin boyutu okunur. JPEG ve WEBP'de işin boyutu saklanır.
        found = png_dimensions(data) if content_type == "image/png" else None
        if found is not None and found != (width, height):
            logger.warning("media.size_mismatch", extra=self._extra())
            width, height = found
        sealed = await self._parts.cipher.seal(self._file_id, data)
        # Depo çağrısı kendi en kötü süresini, ardından kayıt bir veritabanı denemesini bulmalı.
        reserve = self._limits.storage_worst + self._limits.db_reserve
        spare = self._deadline - asyncio.get_running_loop().time() - reserve
        if spare < 0:
            logger.warning("media.no_time_to_store", extra=self._extra())
            return None
        self._stored = True
        try:
            await self._parts.store.put(self._key, sealed.content, wait=spare)
        except UnavailableError:
            logger.warning("media.store_failed", extra=self._extra())
            return None
        return NewFile(
            id=self._file_id,
            object_key=self._key,
            content_type=content_type,
            size_bytes=len(data),
            width=width,
            height=height,
            key_encrypted=sealed.key_encrypted,
            master_key_id=sealed.master_key_id,
        )

    async def _complete(self, file: NewFile) -> None:
        completed = amounts("completed", self._job.price, self._usage())
        try:
            outcome = await self._write(
                lambda: self._parts.results.complete(self._job, file, completed)
            )
        except ResultRejectedError:
            logger.error("media.result_rejected", extra=self._extra())
            await self._close("save_failed", self._usage())
            return
        if outcome == "closed":
            # Süpürme işi bizden önce kapattı. Dosyanın satırı yok, nesne de kalmamalı.
            logger.warning("media.save_lost", extra=self._extra())
            await self._delete()

    async def _close(self, code: ErrorCode, usage: Usage = NO_USAGE) -> None:
        failed = amounts(code, self._job.price, usage)
        try:
            outcome = await self._write(lambda: self._parts.results.fail(self._job, code, failed))
        except ResultRejectedError:
            # İşi süpürme kapatır, nesneyi de o siler.
            logger.error("media.result_rejected", extra=self._extra(error_code=code))
            return
        if outcome in ("failed", "closed") and self._stored:
            await self._delete()

    async def _write[T](self, write: Callable[[], Awaitable[T]]) -> T | None:
        """Yazmayı son tarihe kadar dener. Yetişmezse None: işi süpürme kapatır.

        Belirsiz kalan bir denemenin sonucunu sıradaki deneme okur (ports/job_results.py).
        """
        loop = asyncio.get_running_loop()
        while (left := self._deadline - loop.time()) > 0:
            try:
                async with asyncio.timeout(min(self._limits.db_attempt, left)) as timeout:
                    return await write()
            except UnavailableError:
                pass
            except TimeoutError:
                if not timeout.expired():
                    raise
            logger.warning("media.save_retried", extra=self._extra())
            await asyncio.sleep(max(0.0, min(self._limits.retry_delay, self._left())))
        logger.error("media.not_saved", extra=self._extra())
        return None

    async def _delete(self) -> None:
        # Silme kendi en kötü süresine yetişmeyecekse hiç başlamaz. Kalan nesneyi #356 bulur.
        if self._left() < self._limits.storage_worst:
            logger.warning("files.delete_failed", extra=self._extra())
            return
        try:
            await self._parts.store.delete(self._key, wait=self._limits.delete_wait)
        except UnavailableError:
            logger.warning("files.delete_failed", extra=self._extra())

    def _left(self) -> float:
        return self._deadline - asyncio.get_running_loop().time()

    def _usage(self) -> Usage:
        if self._result is None:
            return NO_USAGE
        return Usage(self._result.input_tokens, self._result.output_tokens)

    def _extra(self, **values: str | int) -> dict[str, str | int]:
        return {"job_id": str(self._job.id), "message_id": str(self._job.message_id), **values}
