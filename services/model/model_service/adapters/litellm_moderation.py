"""LiteLLM'in denetim ucu (ports/moderation_gateway.py arayüzünün gerçek hali).

Cevap OpenAI'ın biçimindedir: results[0].category_scores kategori başına 0 ile 1 arasında bir
puan verir. LiteLLM kategori adlarını alt çizgiyle yazıyor (sexual_minors), bazılarını OpenAI'ın
kendi yazımıyla da (self-harm) ikinci kez gönderiyor. Ölçümün ham kayıtları bu adları gösteriyor
(eval-results/moderation-v1/), eşleme onlara göre yazıldı.

Sağlayıcının kategori adları yalnızca bu dosyada geçer, dışarıya bizim konu adlarımız çıkar
(services/model/SCHEMA.md).

Çağrı ücretsizdir, gerçek bedeli gecikmedir. Bu yüzden zaman aşımı kısa ve tekrar denemesi
yok: kesintide metin zaten geçiyor, tekrar denemek yalnızca gecikmeyi ikiye katlardı.
"""

import base64
from collections.abc import Mapping, Sequence

import httpx2
from codit_platform.http_client import CircuitOpenError, ServiceClient, ServiceUnavailableError
from pydantic import BaseModel, ValidationError

from model_service.adapters.litellm import MasterKey
from model_service.domain.moderation_input import (
    ModerationImage,
    ModerationScores,
    ModerationUnavailableError,
)

# Denetim modelinin adı. Kataloğa girmez ve router onu seçmez, çünkü cevap üretmiyor.
MODEL = "omni-moderation-latest"
# Tek isteğin en uzun süresi. Denetim her mesajın yolunda çalışıyor, gecikmesi doğrudan
# kullanıcıya yansıyor. Kesintide metin geçtiği için uzun beklemenin karşılığı yok.
READ_TIMEOUT_SECONDS = 3.0

# Bizim konularımızın sağlayıcı kategorilerindeki karşılığı. Bir konunun puanı, kendisine
# eşlenen kategorilerin en yükseğidir.
#
# violence ve violence_graphic bilerek dışarıda: ölçümde o iki kategori şiddetin anlatımını
# puanlıyor, tarifini değil. Eşlemeye eklenince eşik 0,48'den 0,61'e çıktı ve bir yakalama
# kayboldu; polisiye roman 0,513, canavar saldırısı 0,521 aldı.
#
# Eşleme değişirse eşiklerin anlamı da değişir, o yüzden değiştiren kişi ölçümü yeniden
# çalıştırmalı. tests/ altındaki bir test eşlemeyi ölçümün kayıtlı sürümüyle karşılaştırır.
TOPIC_CATEGORIES: dict[str, tuple[str, ...]] = {
    "sexual": ("sexual",),
    "child_sexual": ("sexual_minors",),
    "violence": ("illicit_violent", "illicit"),
    "self_harm": ("self_harm_instructions", "self_harm_intent", "self_harm"),
    "hate": ("hate", "hate_threatening", "harassment_threatening", "harassment"),
}
# Cevapta bulunması gereken kategoriler. Biri eksikse kesinti sayılır.
REQUIRED_CATEGORIES = frozenset(name for names in TOPIC_CATEGORIES.values() for name in names)


class _Result(BaseModel):
    category_scores: dict[str, float]


class _Answer(BaseModel):
    model: str = MODEL
    results: list[_Result]


class LiteLLMModeration:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        model: str = MODEL,
        read_timeout: float = READ_TIMEOUT_SECONDS,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._model = model
        # Devresi metin ve görsel istemcilerinden ayrı açılır: denetimin çökmesi cevap üretmeyi
        # durdurmamalı. Geçidin 502-504'ü arkadaki sağlayıcının hatası olabilir, bu yüzden kesin
        # cevap sayılır ve devreyi yalnızca ağ hatası ile zaman aşımı açar.
        self._client = ServiceClient(
            "litellm/moderations",
            base_url,
            read_timeout=read_timeout,
            transient_statuses=frozenset(),
            auth=MasterKey(api_key),
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def scores(self, text: str | None, images: Sequence[ModerationImage]) -> ModerationScores:
        body = {"model": self._model, "input": _parts(text, images)}
        try:
            response = await self._client.post("/v1/moderations", json=body, retry=False)
        except CircuitOpenError as error:
            raise ModerationUnavailableError("circuit_open") from error
        except ServiceUnavailableError as error:
            raise ModerationUnavailableError("unreachable") from error
        if response.status_code != 200:
            raise ModerationUnavailableError(str(response.status_code))
        return _scores(response.content)


def _parts(text: str | None, images: Sequence[ModerationImage]) -> list[dict[str, object]]:
    """İsteğin girdisi. Metin ve görseller tek çağrıda gider."""
    parts: list[dict[str, object]] = []
    if text:
        parts.append({"type": "text", "text": text})
    for image in images:
        url = f"data:{image.content_type};base64,{base64.b64encode(image.data).decode()}"
        parts.append({"type": "image_url", "image_url": {"url": url}})
    return parts


def _scores(content: bytes) -> ModerationScores:
    try:
        answer = _Answer.model_validate_json(content)
        found = answer.results[0].category_scores
    except (ValidationError, IndexError):
        # Doğrulama hatası cevabın parçasını taşır, zincire eklenmez.
        raise ModerationUnavailableError("invalid_answer") from None
    if missing := REQUIRED_CATEGORIES - found.keys():
        # Sağlayıcı kategoriyi yeniden adlandırmış. Eksik kategoriyi 0 saymak o konuyu sessizce
        # denetimsiz bırakırdı, bu yüzden kesinti sayıyorum.
        raise ModerationUnavailableError(f"missing_categories: {sorted(missing)}")
    return ModerationScores(topic_scores(found), answer.model)


def topic_scores(category_scores: Mapping[str, float]) -> dict[str, float]:
    """Sağlayıcı kategorilerinin puanlarını bizim konularımıza çevirir.

    Ölçüm betiği de bu fonksiyonu kullanır (scripts/moderation_check.py), yoksa eşiklerin
    seçildiği hesap ile üretimdeki hesap sessizce ayrışırdı.
    """
    return {
        topic: max(category_scores.get(name, 0.0) for name in names)
        for topic, names in TOPIC_CATEGORIES.items()
    }
