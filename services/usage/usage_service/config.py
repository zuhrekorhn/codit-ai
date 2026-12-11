"""usage servisinin ayarları."""

from codit_platform.config import PlatformSettings
from pydantic import Field, SecretStr


class UsageSettings(PlatformSettings):
    # .env dosyası bütün servislerin ortak dosyası. Bu yüzden ayarın adı
    # servisin adıyla başlıyor: USAGE_DATABASE_URL.
    # SecretStr: adreste parola var, ayarlar yanlışlıkla log'a yazılsa da görünmez.
    database_url: SecretStr = Field(validation_alias="USAGE_DATABASE_URL")
