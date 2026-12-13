"""chat servisinin ayarları."""

from codit_platform.config import KeycloakSettings, PlatformSettings
from pydantic import AnyHttpUrl, Field, SecretStr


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


class ChatApiSettings(ChatKeySettings, KeycloakSettings):
    """API'nin ayarları. Kullanıcının token'ı Keycloak'ın anahtarlarıyla doğrulanır."""

    # chat'in model'i çağırırken kullandığı servis token'ının sırrı.
    keycloak_client_secret: SecretStr = Field(validation_alias="KEYCLOAK_CHAT_CLIENT_SECRET")
    model_url: AnyHttpUrl
    # Kullanıcı başına hız sınırının sayacı. Adreste parola var.
    redis_url: SecretStr = Field(validation_alias="CHAT_REDIS_URL")
    # Bir kullanıcının dakikada isteyebileceği cevap. Yeni mesaj ve yeniden üretme birlikte sayılır.
    answers_per_minute: int = Field(default=20, gt=0, validation_alias="CHAT_ANSWERS_PER_MINUTE")


class ChatWorkerSettings(ChatSettings):
    """chat-worker'ın ayarları. API'nin ve migration'ların RabbitMQ'ya ihtiyacı yok."""

    # Adresteki parola URL'e uygun yazılmalı (özel karakterler %xx olarak).
    rabbitmq_url: SecretStr = Field(validation_alias="RABBITMQ_URL")
