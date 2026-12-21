"""media-jobs servisinin ayarları."""

from codit_platform.config import KeycloakSettings, PlatformSettings
from pydantic import Field, SecretStr


class MediaJobsSettings(PlatformSettings):
    """Migration'ların ihtiyaç duyduğu ayar. API ve worker kendi ayarlarını buna ekler."""

    # .env dosyası bütün servislerin ortak dosyası. Bu yüzden ayarın adı
    # servisin adıyla başlıyor: MEDIA_JOBS_DATABASE_URL.
    # SecretStr: adreste parola var, ayarlar yanlışlıkla log'a yazılsa da görünmez.
    database_url: SecretStr = Field(validation_alias="MEDIA_JOBS_DATABASE_URL")


class MediaJobsApiSettings(MediaJobsSettings, KeycloakSettings):
    """API'nin ayarları. Kullanıcının ve chat'in token'ı Keycloak'ın anahtarlarıyla doğrulanır."""
