"""billing servisinin ayarları."""

from codit_platform.config import KeycloakSettings, PlatformSettings
from pydantic import Field, SecretStr


class BillingSettings(PlatformSettings):
    """Migration'ların ihtiyaç duyduğu ayar. API kendi ayarlarını buna ekler."""

    # .env dosyası bütün servislerin ortak dosyası. Bu yüzden ayarın adı
    # servisin adıyla başlıyor: BILLING_DATABASE_URL.
    # SecretStr: adreste parola var, ayarlar yanlışlıkla log'a yazılsa da görünmez.
    database_url: SecretStr = Field(validation_alias="BILLING_DATABASE_URL")


class BillingApiSettings(BillingSettings, KeycloakSettings):
    """API'nin ayarları. Kullanıcının token'ı Keycloak'ın anahtarlarıyla doğrulanır."""
