"""Görsel isteği: sohbet açma ve var olan sohbete görsel isteği gönderme.

İstek iki yoldan gelir. "+" menüsünde kullanıcının metni olduğu gibi çizilir. Yazıyla istenen
görselde (ADR 0018) SendMessage çizimin tarifini verir, drawing odur. Kullanıcı metnine boyut
yazdıysa oran ona göre seçilir (ADR 0022). Hazırlanamayan boyut iş açılmadan reddedilir.

Sıra ADR 0011'in "Görsel cevabı" bölümünde ve contracts/openapi/chat.yaml'da (sendImageMessage).
Görselin kredisini media-jobs ayırır, son durumunu da o belirler. chat yalnızca mesajı yazar.

1. Idempotency-Key'e bakılır, sonra hız sınırı sayılır.
2. Cevabın kimliği anahtardan türetilir. Aynı istek ikinci bir iş açmaz, çünkü createJob
   message_id'de tekrarı tanır.
3. media-jobs'ta iş açılır, kredi orada ayrılır. Kesin bir retle hiçbir şey yazılmaz.
4. Kullanıcı mesajı ve bekleyen cevap sohbet kilidiyle tek transaction'da yazılır. Transaction
   kaybedilirse ya da sonucu belirsizse iş iptal edilir.
5. Görsel başlatılır. Başlatılamazsa iş iptal edilir, mesajı media.failed olayı kapatır.
"""

import logging
import uuid
from collections.abc import Awaitable, Callable, Sequence

from chat_service.application.read_messages import ReadMessages
from chat_service.application.send_message import RequestKeyReusedError, RequestReplayedError
from chat_service.domain.content import (
    Content,
    InvalidContentError,
    check_user_content,
    title_from,
)
from chat_service.domain.conversation import (
    AnswerInProgressError,
    CannotRegenerateError,
    ModelPreference,
    NewConversation,
    NewTurn,
    NewVersion,
    RecordedRequest,
    RequestAlreadyRecordedError,
    RequestKey,
    Selection,
)
from chat_service.domain.history import Turn
from chat_service.domain.image import ImageOptions
from chat_service.domain.owner import Member
from chat_service.domain.requested_size import crop_note, with_common_aspect, with_typed_size
from chat_service.ports.answer_limit import AnswerLimit
from chat_service.ports.conversations import ConversationRepository
from chat_service.ports.image_jobs import (
    ImageJobRefusedError,
    ImageJobRequest,
    ImageJobs,
    ImageModelNotAvailableError,
    OpenedImageJob,
)
from chat_service.ports.media_conversations import MediaJobsUnavailableError

logger = logging.getLogger(__name__)

# Görsel modeline gidecek metnin sınırı (media-jobs.yaml, StartRequest).
MAX_PROMPT_CHARACTERS = 4_000
TASK_TYPE = "image_generation"
# Görselde sınıflandırıcı çalışmaz, model kullanıcının seçtiği moddan gelir.
CLASSIFIER_VERSION = "none"
AUTO = ModelPreference("auto", None)
# Yazıyla istenen görselin ayarı, sohbette daha önce görsel yoksa.
DEFAULT_IMAGE = ImageOptions("square", "medium")


class SendImage:
    def __init__(
        self,
        conversations: ConversationRepository,
        read: ReadMessages,
        jobs: ImageJobs,
        limit: AnswerLimit,
    ) -> None:
        self._conversations = conversations
        self._read = read
        self._jobs = jobs
        self._limit = limit

    async def start_conversation(
        self,
        owner: Member,
        content: Content,
        image: ImageOptions | None,
        key: RequestKey,
        *,
        preference: ModelPreference = AUTO,
        drawing: str | None = None,
    ) -> uuid.UUID:
        """Sohbeti görsel isteğiyle açar ve bekleyen cevabın kimliğini döner."""
        prompt = _prompt(content) if drawing is None else drawing
        await self._check_key(owner, key)
        image = with_typed_size(image or DEFAULT_IMAGE, _text(content))
        conversation = NewConversation(uuid.uuid4(), owner, title_from(content), preference)
        return await self._send(
            owner,
            conversation.id,
            prompt,
            image,
            key,
            save=lambda answer_id, selection, job_id, drawn: self._conversations.start(
                conversation, _turn(1, content, drawn, answer_id, selection, job_id, drawing), key
            ),
            is_counted=drawing is not None,
        )

    async def add_message(
        self,
        owner: Member,
        conversation_id: uuid.UUID,
        content: Content,
        image: ImageOptions | None,
        key: RequestKey,
        *,
        drawing: str | None = None,
    ) -> uuid.UUID:
        """Var olan sohbete görsel isteği ekler. Sohbetin model seçimi görseli etkilemez.

        image verilmezse sohbetteki son görselin ayarı kullanılır, yazılmış boyutu da kalır.
        """
        prompt = _prompt(content) if drawing is None else drawing
        await self._check_key(owner, key)
        state = await self._conversations.load(owner, conversation_id)
        if state.open_answer_id is not None:
            raise AnswerInProgressError(state.open_answer_id)
        options = with_typed_size(image or _last_options(state.turns), _text(content))
        return await self._send(
            owner,
            conversation_id,
            prompt,
            options,
            key,
            save=lambda answer_id, selection, job_id, drawn: self._conversations.add_turn(
                owner,
                conversation_id,
                _turn(state.next_seq, content, drawn, answer_id, selection, job_id, drawing),
                key,
                after=state.latest_answer_id,
            ),
            is_counted=drawing is not None,
        )

    async def regenerate(self, owner: Member, message_id: uuid.UUID, key: RequestKey) -> uuid.UUID:
        """Son sıranın görselini aynı metin ve ayarla yeniden oluşturur, yeni sürüm açar.

        Başarılı görsel de yeniden oluşturulabilir. Her sürüm ayrı bir iştir ve ayrıca
        ücretlendirilir. Mesaj yoksa MessageNotFoundError, son sıranın görsel cevabı değilse
        CannotRegenerateError verir.
        """
        await self._check_key(owner, key)
        message = await self._read.one(owner, message_id)
        conversation_id, seq = message.conversation_id, message.seq
        state = await self._conversations.load(owner, conversation_id)
        turn = state.turns[-1]
        if message.role != "assistant" or seq + 1 != state.next_seq or turn.image is None:
            raise CannotRegenerateError(message_id)
        if state.open_answer_id is not None:
            raise AnswerInProgressError(state.open_answer_id)
        image = turn.image
        # Tarifin her sürümde aynısı durur. "+" menüsünden istenen görselde yoktur, soru çizilir.
        drawing = "".join(part.text for part in turn.answers[-1].content) or None
        variant = max(answer.variant for answer in turn.answers) + 1
        return await self._send(
            owner,
            conversation_id,
            drawing or _prompt(turn.question),
            image,
            key,
            save=lambda answer_id, selection, job_id, drawn: self._conversations.add_version(
                owner,
                conversation_id,
                NewVersion(
                    seq,
                    variant,
                    answer_id,
                    selection,
                    image=drawn,
                    media_job_id=job_id,
                    drawing=drawing,
                ),
                key,
                after=state.latest_answer_id,
            ),
        )

    async def _send(
        self,
        owner: Member,
        conversation_id: uuid.UUID,
        prompt: str,
        image: ImageOptions,
        key: RequestKey,
        *,
        save: Callable[[uuid.UUID, Selection, uuid.UUID, ImageOptions], Awaitable[None]],
        is_counted: bool = False,
    ) -> uuid.UUID:
        """save cevabın kimliğini, seçimini, işin kimliğini ve çizilen ayarı alıp satırları yazar.

        Görsel kırpılacaksa isteme not eklenir. Not kaydedilmez, her üretimde yeniden yazılır.
        is_counted: SendMessage bu isteği hız sınırında saydı.
        """
        if not is_counted:
            await self._limit.check(owner.person_id)
        answer_id = uuid.uuid5(owner.scope_id, str(key.key))
        sent = _with_note(prompt, image)
        try:
            job = await self._open(owner, conversation_id, answer_id, sent, image, key)
        except ImageModelNotAvailableError:
            common = with_common_aspect(image)
            if common is None:
                raise
            image, sent = common, _with_note(prompt, common)
            job = await self._open(owner, conversation_id, answer_id, sent, image, key)
        selection = Selection("auto", None, job.model_id, None, TASK_TYPE, CLASSIFIER_VERSION)
        try:
            await save(answer_id, selection, job.job_id, image)
        except RequestAlreadyRecordedError as error:
            # Aynı anahtarlı istek önce yazdı. O da görselse kimlik aynıdır ve iş onundur. Metin
            # olarak cevaplandıysa bu iş sahipsiz kalır.
            if error.recorded.answer_id != answer_id:
                await self._cancel(answer_id)
            raise _repeated(error.recorded, key) from None
        except BaseException:
            # Satır yazılmadı ya da yazılıp yazılmadığı belli değil. Yazıldıysa mesajı iptalin
            # media.failed olayı kapatır.
            await self._cancel(answer_id)
            raise
        await self._start(answer_id, sent)
        return answer_id

    async def _open(
        self,
        owner: Member,
        conversation_id: uuid.UUID,
        answer_id: uuid.UUID,
        prompt: str,
        image: ImageOptions,
        key: RequestKey,
    ) -> OpenedImageJob:
        request = ImageJobRequest(
            answer_id,
            conversation_id,
            owner.workspace_id,
            owner.user_id,
            None,
            image,
            len(prompt.encode()),
        )
        try:
            job = await self._jobs.create(request)
        except ImageJobRefusedError:
            # Anahtar başka bir istekte kullanılmış ya da bu anahtarın denemesi iptal edilmiş.
            # İki durumda da istemci yeni bir anahtarla göndermeli. Yazıyla istenen görselde aynı
            # istek farklı bir tarifle gelebilir. İlk gelen mesajı yazdıysa cevap onundur.
            await self._check_key(owner, key)
            raise RequestKeyReusedError from None
        except MediaJobsUnavailableError:
            # İş açılmış ama cevabı yolda kaybolmuş olabilir.
            await self._cancel(answer_id)
            raise
        if job.status != "reserved":
            # İş bu anahtarla daha önce açılmış. Aynı istek arada mesajı yazdıysa cevap onundur.
            # Yazmadıysa ilk deneme iptal edildi, istemci yeni bir anahtarla göndermeli.
            await self._check_key(owner, key)
            raise RequestKeyReusedError
        return job

    async def _start(self, answer_id: uuid.UUID, prompt: str) -> None:
        try:
            outcome = await self._jobs.start(answer_id, prompt)
        except MediaJobsUnavailableError:
            logger.warning("chat.image_not_started", extra={"message_id": str(answer_id)})
            await self._cancel(answer_id)
            return
        if outcome != "started":
            # İş kapanmış ya da yok. Mesajı olay ya da bekçi kapatır.
            logger.warning(
                "chat.image_start_skipped",
                extra={"message_id": str(answer_id), "outcome": outcome},
            )

    async def _cancel(self, answer_id: uuid.UUID) -> None:
        """İptal edilemezse iş reserved kalır. media-jobs onu 2 dakikada süpürür."""
        try:
            await self._jobs.cancel(answer_id)
        except Exception:
            logger.warning("chat.image_not_cancelled", extra={"message_id": str(answer_id)})

    async def _check_key(self, owner: Member, key: RequestKey) -> None:
        recorded = await self._conversations.find_request(owner, key.key)
        if recorded is not None:
            raise _repeated(recorded, key)


def _turn(
    seq: int,
    content: Content,
    image: ImageOptions,
    answer_id: uuid.UUID,
    selection: Selection,
    job_id: uuid.UUID,
    drawing: str | None,
) -> NewTurn:
    return NewTurn(
        seq,
        uuid.uuid4(),
        content,
        answer_id,
        selection,
        image=image,
        media_job_id=job_id,
        drawing=drawing,
    )


def _last_options(turns: Sequence[Turn]) -> ImageOptions:
    images = (turn.image for turn in reversed(turns) if turn.image is not None)
    return next(images, DEFAULT_IMAGE)


def _prompt(content: Content) -> str:
    """Görsel modeline gidecek metin. Metin sohbetindeki kurallar, görselin 4.000 karakterlik
    sınırıyla. Parçalar satır sonuyla birleşir, satır sonları da sınıra girer."""
    check_user_content(content, MAX_PROMPT_CHARACTERS)
    prompt = _text(content)
    if len(prompt) > MAX_PROMPT_CHARACTERS:
        raise InvalidContentError("too_long")
    return prompt


def _with_note(prompt: str, image: ImageOptions) -> str:
    note = crop_note(image)
    return prompt + note if len(prompt) + len(note) <= MAX_PROMPT_CHARACTERS else prompt


def _text(content: Content) -> str:
    return "\n".join(part.text for part in content)


def _repeated(recorded: RecordedRequest, key: RequestKey) -> Exception:
    if recorded.request_hash != key.request_hash:
        return RequestKeyReusedError()
    return RequestReplayedError(recorded.answer_id)
