"""model servisinin ayarları."""

from pathlib import Path
from typing import Self

from codit_platform.config import KeycloakSettings, PlatformSettings
from codit_platform.db import MAX_CONNECTIONS
from pydantic import AnyHttpUrl, Field, SecretStr, model_validator


class ModelSettings(PlatformSettings):
    """Migration'ların ve başlangıç verisinin ihtiyaç duyduğu ayarlar."""

    # .env dosyası bütün servislerin ortak dosyası. Bu yüzden ayarın adı
    # servisin adıyla başlıyor: MODEL_DATABASE_URL.
    # SecretStr: adreste parola var, ayarlar yanlışlıkla log'a yazılsa da görünmez.
    database_url: SecretStr = Field(validation_alias="MODEL_DATABASE_URL")
    # Soru setlerinin klasörü. İmajda paket başka yere kurulduğu için Dockerfile yolu söyler.
    evals_dir: Path = Field(
        default=Path(__file__).parents[1] / "evals", validation_alias="MODEL_EVALS_DIR"
    )


class ModelWorkerSettings(ModelSettings):
    """model-worker'ın ayarları. API'nin ve migration'ların RabbitMQ'ya ihtiyacı yok."""

    # Adresteki parola URL'e uygun yazılmalı (özel karakterler %xx olarak).
    rabbitmq_url: SecretStr = Field(validation_alias="RABBITMQ_URL")
    # Soru setlerini worker sorar.
    litellm_url: AnyHttpUrl
    litellm_key: SecretStr = Field(validation_alias="LITELLM_MODEL_KEY")
    # Çalışmayan sağlayıcı anahtarlarının kaydı, API'yle ortak. Adreste parola var.
    redis_url: SecretStr = Field(validation_alias="MODEL_REDIS_URL")
    # Düşünen model uzun süre hiçbir şey göndermeyebilir. Sınavda bekleyen bir kullanıcı yok, bu
    # yüzden sınır sohbettekinden geniş.
    eval_silence_seconds: float = Field(
        default=180.0, gt=0, validation_alias="MODEL_EVAL_SILENCE_SECONDS"
    )
    # Listedeki yeni fiyat kendiliğinden yazılsın mı? Kapalıyken de karşılaştırılır, her değişiklik
    # yöneticiye sorulur (ADR 0019).
    price_updates: bool = Field(default=False, validation_alias="MODEL_PRICE_UPDATES")


class ModelApiSettings(ModelSettings, KeycloakSettings):
    """API'nin ayarları. Çağıran servisin token'ı Keycloak'ın anahtarlarıyla doğrulanır."""

    # Metin modellerine giden yol ve anahtarı (ADR 0010).
    litellm_url: AnyHttpUrl
    litellm_key: SecretStr = Field(validation_alias="LITELLM_MODEL_KEY")
    # Yalnızca sağlayıcı anahtarlarını yazabilen ayrı anahtar.
    litellm_provider_keys_key: SecretStr = Field(validation_alias="LITELLM_PROVIDER_KEYS_KEY")
    # Cevabı üretilen mesajların kaydı. Adreste parola var.
    redis_url: SecretStr = Field(validation_alias="MODEL_REDIS_URL")
    # Model bu kadar saniye hiçbir şey göndermezse cevap vermiyor sayılır.
    silence_timeout_seconds: float = Field(
        default=60.0, gt=0, validation_alias="MODEL_SILENCE_TIMEOUT_SECONDS"
    )
    # Sırada başka model varsa ilk metne kadar bu kadar beklenir.
    fallback_silence_seconds: float = Field(
        default=30.0, gt=0, validation_alias="MODEL_FALLBACK_SILENCE_SECONDS"
    )
    # Bu sürecin veritabanına açacağı en fazla bağlantı.
    db_max_connections: int = Field(
        default=MAX_CONNECTIONS, gt=0, validation_alias="MODEL_DB_MAX_CONNECTIONS"
    )
    # Soru setinin harcama sınırları, USD mikro-cent (1 dolar = 100.000.000).
    eval_run_limit: int = Field(default=200_000_000, ge=0, validation_alias="MODEL_EVAL_RUN_LIMIT")
    eval_monthly_limit: int = Field(
        default=1_000_000_000, ge=0, validation_alias="MODEL_EVAL_MONTHLY_LIMIT"
    )

    @model_validator(mode="after")
    def _fallback_comes_first(self) -> Self:
        if self.fallback_silence_seconds > self.silence_timeout_seconds:
            raise ValueError(
                "MODEL_FALLBACK_SILENCE_SECONDS, MODEL_SILENCE_TIMEOUT_SECONDS'tan uzun olamaz"
            )
        return self
