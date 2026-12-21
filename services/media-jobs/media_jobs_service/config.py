"""media-jobs servisinin ayarları."""

from codit_platform.config import KeycloakSettings, PlatformSettings
from pydantic import AnyHttpUrl, Field, SecretStr


class MediaJobsSettings(PlatformSettings):
    """Migration'ların ihtiyaç duyduğu ayar. API ve worker kendi ayarlarını buna ekler."""

    # .env dosyası bütün servislerin ortak dosyası. Bu yüzden ayarın adı
    # servisin adıyla başlıyor: MEDIA_JOBS_DATABASE_URL.
    # SecretStr: adreste parola var, ayarlar yanlışlıkla log'a yazılsa da görünmez.
    database_url: SecretStr = Field(validation_alias="MEDIA_JOBS_DATABASE_URL")


class MediaJobsApiSettings(MediaJobsSettings, KeycloakSettings):
    """API'nin ayarları. Kullanıcının ve chat'in token'ı Keycloak'ın anahtarlarıyla doğrulanır."""

    # media-jobs'un servis token'ını almak için kullandığı sır.
    keycloak_client_secret: SecretStr = Field(validation_alias="KEYCLOAK_MEDIA_JOBS_CLIENT_SECRET")
    # Görselin modeli ve fiyat kopyası buradan alınır.
    model_url: AnyHttpUrl
    # İş açılırken yer ayrılan servis. Cevap vermezse iş reserved olmaz.
    billing_url: AnyHttpUrl
    # Bütün kopyalarda aynı anda açık en fazla iş (reserving, reserved, running). Sınır
    # kapasite içindir, parayı billing'in freni sınırlar. Fazlası 503 alır.
    max_open_jobs: int = Field(default=50, gt=0, validation_alias="MEDIA_JOBS_MAX_OPEN_JOBS")
    # Bu sürecin veritabanına açacağı en fazla bağlantı. Worker kendi havuzunu açar.
    db_max_connections: int = Field(
        default=10, gt=0, validation_alias="MEDIA_JOBS_DB_MAX_CONNECTIONS"
    )
