"""Kullanıcının mesajı hangi türden iş istiyor? Yönlendiriciye sorulur, seçimi değiştirmez (#348).

Doğruluğu services/model/evals/README.md dosyasında. Türler soru setindekilerle aynıdır.
"""

import json
from dataclasses import dataclass

from model_service.domain.selection import NO_CLASSIFIER, ReasoningEffort

# Aşağıdaki metin ya da tür listesi değişince artar ve ölçüm yeniden yapılır.
QUESTION_VERSION = "llm-v1"

TASK_TYPES = {
    "coding": "kod, formül, komut ya da betik yazma, hata bulma, yazılım sorusu",
    "translation": "çeviri",
    "summarization": "verilen metni özetleme, sadeleştirme ya da ondan bilgi çıkarma",
    "writing": "metin yazma ve düzeltme",
    "math": "hesap ve matematik problemi",
    "reasoning": "akıl yürütme, karar verme, plan ve karşılaştırma",
    "knowledge": "bilgi sorma, konu anlatma",
    "simple_chat": "selam, sohbet, teşekkür, kısa günlük tavsiye",
}
# Panelden yazılan görsel bölümünün altına eklenir.
TASK_SECTION = (
    "Ayrıca son mesajın ne tür bir iş istediğini task_type alanına yaz. "
    "Görsel kararını bu alan değiştirmez. Türler:\n"
    + "\n".join(f"- {name}: {meaning}" for name, meaning in TASK_TYPES.items())
)


@dataclass(frozen=True)
class TaskGuess:
    # None: hiç sorulmadı ya da cevap alınamadı. Hangisi olduğunu classifier_version söyler.
    task_type: str | None = None
    classifier_version: str = NO_CLASSIFIER


NOT_ASKED = TaskGuess()


def classifier_version(gateway_model_name: str, effort: ReasoningEffort | None) -> str:
    """Yönlendiricinin modeli panelden değişir. Hangi modelin tahmini olduğu kayıttan okunur."""
    return f"{QUESTION_VERSION}/{gateway_model_name}/{effort or 'default'}"


def read_task_type(answer: str) -> str | None:
    """Listede olmayan tür yok sayılır, modelin yazdığı serbest metin kayda geçmez."""
    try:
        task_type = json.loads(answer)["task_type"]
    except (ValueError, TypeError, KeyError):
        return None
    return task_type if isinstance(task_type, str) and task_type in TASK_TYPES else None
