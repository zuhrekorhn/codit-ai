"""account servisinin ayarları."""

from codit_platform.config import KeycloakSettings, PlatformSettings
from pydantic import Field, SecretStr


class AccountSettings(PlatformSettings):
    """Migration'ların ihtiyaç duyduğu ayarlar."""

    # .env dosyası bütün servislerin ortak dosyası. Bu yüzden ayarın adı
    # servisin adıyla başlıyor: ACCOUNT_DATABASE_URL.
    # SecretStr: adreste parola var, ayarlar yanlışlıkla log'a yazılsa da görünmez.
    database_url: SecretStr = Field(validation_alias="ACCOUNT_DATABASE_URL")


class AccountApiSettings(AccountSettings, KeycloakSettings):
    """API'nin ayarları. Migration'ların Keycloak'a ihtiyacı yok."""

    # account-service istemcisinin sırrı. uid ve wids bu istemciyle Keycloak'a yazılır.
    keycloak_client_secret: SecretStr = Field(validation_alias="KEYCLOAK_ACCOUNT_CLIENT_SECRET")
