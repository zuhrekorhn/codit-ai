"""chat servisinin ayarları."""

from typing import Annotated, Any

from codit_platform.config import KeycloakSettings, PlatformSettings
from codit_platform.db import MAX_CONNECTIONS
from pydantic import AnyHttpUrl, BeforeValidator, Field, SecretStr, StringConstraints
from pydantic_settings import NoDecode


def _split(value: Any) -> Any:
    return [item.strip() for item in value.split(",")] if isinstance(value, str) else value


# Bir onay metni ve sürümü, ör. terms:v1.
ConsentVersion = Annotated[str, StringConstraints(pattern=r"^[a-z_]+:\w+$")]


class ChatSettings(PlatformSettings):
    # .env dosyası bütün servislerin ortak dosyası. Bu yüzden ayarın adı
    # servisin adıyla başlıyor: CHAT_DATABASE_URL.
    # SecretStr: adreste parola var, ayarlar yanlışlıkla log'a yazılsa da görünmez.
    database_url: SecretStr = Field(validation_alias="CHAT_DATABASE_URL")


class ChatKeySettings(ChatSettings):
    """Mesajları şifreleyen ya da açan süreçlerin ayarları. Worker ve migration'lar ana anahtarı
    görmez, çünkü ona ihtiyaçları yok."""

    # Biçimi adapters/env_master_key.py'de.
    master_keys: SecretStr = Field(validation_alias="CHAT_MASTER_KEYS")


class _ModelSettings(PlatformSettings):
    """model'i servis token'ıyla çağıran süreçlerin ortak ayarları."""

    keycloak_url: AnyHttpUrl
    # chat'in servis token'ını almak için kullandığı sır.
    keycloak_client_secret: SecretStr = Field(validation_alias="KEYCLOAK_CHAT_CLIENT_SECRET")
    model_url: AnyHttpUrl


class ChatApiSettings(ChatKeySettings, _ModelSettings, KeycloakSettings):
    """API'nin ayarları. Kullanıcının token'ı Keycloak'ın anahtarlarıyla doğrulanır."""

    # Misafirin ücretsiz hakkı ve token'ının açık anahtarları account'tadır (ADR 0014).
    account_url: AnyHttpUrl
    # Cevaptan önce kredinin ayrıldığı servis. Cevap vermezse mesaj modele gitmez.
    billing_url: AnyHttpUrl
    # Görsel işini açan, başlatan ve iptal eden servis (ADR 0011, "Görsel cevabı").
    media_jobs_url: AnyHttpUrl
    # Cevap istemek için token'da bulunması gereken onaylar, ör. terms:v1,privacy_notice:v1.
    # account ile aynı değeri okur (ADR 0013). Varsayılanı yok: unutulursa servis açılmasın.
    # NoDecode: pydantic-settings listeyi JSON sanıp çözmeye çalışmasın.
    required_consents: Annotated[frozenset[ConsentVersion], NoDecode, BeforeValidator(_split)] = (
        Field(min_length=1, validation_alias="REQUIRED_CONSENTS")
    )
    # Kullanıcı başına hız sınırının sayacı. Adreste parola var.
    redis_url: SecretStr = Field(validation_alias="CHAT_REDIS_URL")
    # Bir kullanıcının dakikada isteyebileceği cevap. Yeni mesaj ve yeniden üretme birlikte sayılır.
    answers_per_minute: int = Field(default=20, gt=0, validation_alias="CHAT_ANSWERS_PER_MINUTE")
    # Bu sürecin aynı anda üreteceği en fazla cevap (ADR 0011). Fazlası 503 alır.
    max_answers: int = Field(default=200, gt=0, validation_alias="CHAT_MAX_ANSWERS")
    # Uzun sohbetin eski bölümünün yerine özeti gider (ADR 0020). Kapalıyken yeni özet çıkmaz,
    # hazır özetler de kullanılmaz.
    summaries: bool = Field(default=False, validation_alias="CHAT_SUMMARIES")
    # Bu sürecin veritabanına açacağı en fazla bağlantı.
    db_max_connections: int = Field(
        default=MAX_CONNECTIONS, gt=0, validation_alias="CHAT_DB_MAX_CONNECTIONS"
    )


class ChatWorkerSettings(ChatSettings, _ModelSettings):
    """chat-worker'ın ayarları. API'nin ve migration'ların RabbitMQ'ya ihtiyacı yok."""

    # Adresteki parola URL'e uygun yazılmalı (özel karakterler %xx olarak).
    rabbitmq_url: SecretStr = Field(validation_alias="RABBITMQ_URL")
    # Görselli sohbetlerin listesi günde bir buradan alınır (application/reconcile_media.py).
    media_jobs_url: AnyHttpUrl
    # Kapalıyken karşılaştırma eksik sohbetleri yalnızca sayar. Sayılara bakıp dışarıdan
    # kullanıcı almadan önce açacağım.
    republish_purged: bool = Field(default=False, validation_alias="CHAT_REPUBLISH_PURGED")
