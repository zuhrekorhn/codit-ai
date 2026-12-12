"""Servislerin ortak ayarları.

Ayarlar ortam değişkenlerinden okunur. Yerelde kökteki .env dosyası da okunur,
Docker'da ise değerler konteynere ortam değişkeni olarak verilir.
Eksik ya da yanlış bir ayar, servis açılırken hata verir.

Her servis bu sınıftan türeyen kendi ayar sınıfını yazar ve kendi ayarlarını ekler.
"""

from typing import Literal

from pydantic import AnyHttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class PlatformSettings(BaseSettings):
    # .env dosyasında başka servislerin ayarları da durur, bunlar yok sayılır.
    # hide_input_in_errors: eksik bir ayarın hatası, .env'den okunan değerleri (parolaları)
    # hata metnine yazmasın. Servis açılamazsa bu metin log'a düşer.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    log_level: LogLevel = "INFO"

    # İzlerin gönderileceği OpenTelemetry adresi (OTLP HTTP), ör. http://otel-lgtm:4318.
    # Ad OpenTelemetry'nin standart ortam değişkeni. Boşsa izler dışarı gönderilmez.
    otel_exporter_otlp_endpoint: AnyHttpUrl | None = None


class KeycloakSettings(PlatformSettings):
    """Token doğrulayan servislerin ek ayarları (codit_platform.auth)."""

    # Açık anahtarların alınacağı adres. Docker'da http://keycloak:8080.
    keycloak_url: AnyHttpUrl
    # Token'daki iss ile harfi harfine karşılaştırılır, bu yüzden düz metin.
    # Docker'da da http://127.0.0.1:8080/realms/codit olur (infra/README.md, Keycloak).
    keycloak_issuer: str
