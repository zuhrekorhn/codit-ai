"""model servisinin ayarları."""

from codit_platform.config import KeycloakSettings, PlatformSettings
from pydantic import Field, SecretStr


class ModelSettings(PlatformSettings):
    """Migration'ların ve başlangıç verisinin ihtiyaç duyduğu ayarlar."""

    # .env dosyası bütün servislerin ortak dosyası. Bu yüzden ayarın adı
    # servisin adıyla başlıyor: MODEL_DATABASE_URL.
    # SecretStr: adreste parola var, ayarlar yanlışlıkla log'a yazılsa da görünmez.
    database_url: SecretStr = Field(validation_alias="MODEL_DATABASE_URL")


class ModelApiSettings(ModelSettings, KeycloakSettings):
    """API'nin ayarları. Çağıran servisin token'ı Keycloak'ın anahtarlarıyla doğrulanır."""
