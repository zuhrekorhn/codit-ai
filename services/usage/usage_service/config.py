"""usage servisinin ayarları."""

from codit_platform.config import KeycloakSettings, PlatformSettings
from pydantic import AnyHttpUrl, Field, SecretStr


class UsageSettings(PlatformSettings):
    """Migration'ların ihtiyaç duyduğu ayar. API ve worker kendi ayarlarını buna ekler."""

    # .env dosyası bütün servislerin ortak dosyası. Bu yüzden ayarın adı
    # servisin adıyla başlıyor: USAGE_DATABASE_URL.
    # SecretStr: adreste parola var, ayarlar yanlışlıkla log'a yazılsa da görünmez.
    database_url: SecretStr = Field(validation_alias="USAGE_DATABASE_URL")


class UsageApiSettings(UsageSettings, KeycloakSettings):
    """API'nin ayarları. Yöneticinin token'ı Keycloak'ın anahtarlarıyla doğrulanır."""

    # Sistem sağlığı ucunun durumunu sorduğu parçalar (ADR 0023).
    account_url: AnyHttpUrl
    chat_url: AnyHttpUrl
    model_url: AnyHttpUrl
    billing_url: AnyHttpUrl
    usage_url: AnyHttpUrl
    media_jobs_url: AnyHttpUrl
    litellm_url: AnyHttpUrl
    # RabbitMQ'nun parola istemeyen ölçüm portu ve Keycloak'ın sağlık portu.
    rabbitmq_metrics_url: AnyHttpUrl
    keycloak_health_url: AnyHttpUrl


class UsageWorkerSettings(UsageSettings):
    """usage-worker'ın ayarları. API'nin ve migration'ların RabbitMQ'ya ihtiyacı yok."""

    # Adresteki parola URL'e uygun yazılmalı (özel karakterler %xx olarak).
    rabbitmq_url: SecretStr = Field(validation_alias="RABBITMQ_URL")
