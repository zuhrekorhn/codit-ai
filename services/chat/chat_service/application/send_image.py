"""Görsel isteği: sohbet açma ve var olan sohbete görsel isteği gönderme.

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
from collections.abc import Awaitable, Callable

from chat_service.application.send_message import RequestKeyReusedError, RequestReplayedError
from chat_service.domain.content import (
    Content,
    InvalidContentError,
    check_user_content,
    title_from,
)
from chat_service.domain.conversation import (
    AnswerInProgressError,
    ModelPreference,
    NewConversation,
    NewTurn,
    RecordedRequest,
    RequestAlreadyRecordedError,
    RequestKey,
    Selection,
)
from chat_service.domain.image import ImageOptions
from chat_service.domain.owner import Member
from chat_service.ports.answer_limit import AnswerLimit
from chat_service.ports.conversations import ConversationRepository
from chat_service.ports.image_jobs import (
    ImageJobRefusedError,
    ImageJobRequest,
    ImageJobs,
    OpenedImageJob,
)
from chat_service.ports.media_conversations import MediaJobsUnavailableError

logger = logging.getLogger(__name__)

# Görsel modeline gidecek metnin sınırı (media-jobs.yaml, StartRequest).
MAX_PROMPT_CHARACTERS = 4_000
TASK_TYPE = "image_generation"
# Görselde sınıflandırıcı çalışmaz, model kullanıcının seçtiği moddan gelir.
CLASSIFIER_VERSION = "none"


class SendImage:
    def __init__(
        self, conversations: ConversationRepository, jobs: ImageJobs, limit: AnswerLimit
    ) -> None:
        self._conversations = conversations
        self._jobs = jobs
        self._limit = limit

    async def start_conversation(
        self, owner: Member, content: Content, image: ImageOptions, key: RequestKey
    ) -> uuid.UUID:
        """Sohbeti görsel isteğiyle açar ve bekleyen cevabın kimliğini döner."""
        prompt = _prompt(content)
        await self._check_key(owner, key)
        conversation = NewConversation(
            uuid.uuid4(), owner, title_from(content), ModelPreference("auto", None)
        )
        return await self._send(
            owner,
            conversation.id,
            content,
            prompt,
            image,
            key,
            save=lambda turn: self._conversations.start(conversation, turn(1), key),
        )

    async def add_message(
        self,
        owner: Member,
        conversation_id: uuid.UUID,
        content: Content,
        image: ImageOptions,
        key: RequestKey,
    ) -> uuid.UUID:
        """Var olan sohbete görsel isteği ekler. Sohbetin model seçimi görseli etkilemez."""
        prompt = _prompt(content)
        await self._check_key(owner, key)
        state = await self._conversations.load(owner, conversation_id)
        if state.open_answer_id is not None:
            raise AnswerInProgressError(state.open_answer_id)
        return await self._send(
            owner,
            conversation_id,
            content,
            prompt,
            image,
            key,
            save=lambda turn: self._conversations.add_turn(
                owner, conversation_id, turn(state.next_seq), key, after=state.latest_answer_id
            ),
        )

    async def _send(
        self,
        owner: Member,
        conversation_id: uuid.UUID,
        content: Content,
        prompt: str,
        image: ImageOptions,
        key: RequestKey,
        *,
        save: Callable[[Callable[[int], NewTurn]], Awaitable[None]],
    ) -> uuid.UUID:
        await self._limit.check(owner.person_id)
        answer_id = uuid.uuid5(owner.scope_id, str(key.key))
        job = await self._open(owner, conversation_id, answer_id, prompt, image, key)
        selection = Selection("auto", None, job.model_id, None, TASK_TYPE, CLASSIFIER_VERSION)

        def turn(seq: int) -> NewTurn:
            return NewTurn(
                seq,
                uuid.uuid4(),
                content,
                answer_id,
                selection,
                image=image,
                media_job_id=job.job_id,
            )

        try:
            await save(turn)
        except RequestAlreadyRecordedError as error:
            # Aynı anahtarlı istek önce yazdı. Kimlik aynı olduğu için iş de onundur, iptal edilmez.
            raise _repeated(error.recorded, key) from None
        except BaseException:
            # Satır yazılmadı ya da yazılıp yazılmadığı belli değil. Yazıldıysa mesajı iptalin
            # media.failed olayı kapatır.
            await self._cancel(answer_id)
            raise
        await self._start(answer_id, prompt)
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
            # İki durumda da istemci yeni bir anahtarla göndermeli.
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


def _prompt(content: Content) -> str:
    """Görsel modeline gidecek metin. Metin sohbetindeki kurallar, görselin 4.000 karakterlik
    sınırıyla. Parçalar satır sonuyla birleşir, satır sonları da sınıra girer."""
    check_user_content(content, MAX_PROMPT_CHARACTERS)
    prompt = "\n".join(part.text for part in content)
    if len(prompt) > MAX_PROMPT_CHARACTERS:
        raise InvalidContentError("too_long")
    return prompt


def _repeated(recorded: RecordedRequest, key: RequestKey) -> Exception:
    if recorded.request_hash != key.request_hash:
        return RequestKeyReusedError()
    return RequestReplayedError(recorded.answer_id)
