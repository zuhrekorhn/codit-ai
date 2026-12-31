"""LiteLLM'de servislerin dar yetkili anahtarlarını ve fiyat listesinin yenilenmesini kurar, sonra
kapanır.

Her servis yalnızca kullandığı uçlara ulaşabilen bir anahtarla bağlanır (ADR 0010). Yönetici
anahtarı (master key) sağlayıcı anahtarlarını da değiştirebildiği için servislere verilmez.

compose'daki litellm-keys adımı her açılışta çalıştırır. Anahtar varsa izinlerini yeniler. .env'de
anahtarın değeri değiştiyse eskisini siler, yani eski değer artık çalışmaz. Anahtarları ekrana
yazmaz.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import quote

GATEWAY = os.environ.get("LITELLM_URL", "http://litellm:4000")
MASTER_KEY = "LITELLM_MASTER_KEY"
# Fiyat listesinin tarihini veren uç bu rolü istiyor. Rol yeni bir uç açmaz, izinli uçların
# listesi rolden önce denetlenir.
VIEWER = "proxy_admin_viewer"

# LiteLLM sağlayıcıların fiyat listesini bu kadar saatte bir internetten yeniler. Belgesinin önerisi
# altı saat. Aralık LiteLLM'in veritabanında durur, her açılışta yeniden yazmak zararsızdır.
PRICE_LIST_HOURS = 6

KEY_PROVIDERS = ("openai", "anthropic", "google", "deepseek")
# Bir sağlayıcının anahtar yuvaları, config.prod.yaml'dakilerle aynı. İlk yuvanın eki yok, #903'ten
# önce girilen anahtar orada kalır.
KEY_SLOTS = ("", "-2", "-3")


@dataclass(frozen=True)
class ServiceKey:
    # LiteLLM'deki adı ve bağlı olduğu kullanıcı.
    name: str
    variable: str
    routes: tuple[str, ...]
    role: str = "internal_user"


KEYS = (
    ServiceKey(
        "model",
        "LITELLM_MODEL_KEY",
        (
            "/v1/chat/completions",
            "/v1/responses",
            "/v1/images/generations",
            # İçerik denetimi (#368). Bu yol yalnızca model anahtarındadır: media-jobs kararı
            # model servisinden sorar, çünkü eşikler ve ayarlar onun veritabanında durur.
            "/v1/moderations",
            "/v1/models",
            "/public/litellm_model_cost_map",
            "/model/cost_map/source",
        ),
        VIEWER,
    ),
    # Sağlayıcı anahtarını yazan tek anahtar. Model çağıramaz. Yalnızca dört sağlayıcının anahtar
    # yuvalarına ulaşır, sağlayıcı adları model servisindeki KeyProvider ile aynıdır.
    ServiceKey(
        "provider-keys",
        "LITELLM_PROVIDER_KEYS_KEY",
        (
            "/credentials",
            *(f"/credentials/{name}{slot}" for name in KEY_PROVIDERS for slot in KEY_SLOTS),
        ),
    ),
    ServiceKey("media-jobs", "LITELLM_MEDIA_JOBS_KEY", ("/v1/images/generations",)),
)


class GatewayError(Exception):
    """LiteLLM'in beklenmeyen cevabı. Gövdesi yazılmaz, içinde anahtar olabilir."""


def call(method: str, path: str, master_key: str, body: dict[str, object] | None = None) -> int:
    request = urllib.request.Request(  # noqa: S310 - adres ortam değişkeninden, iç ağda
        GATEWAY + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {master_key}", "Content-Type": "application/json"},
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            return int(response.status)
    except urllib.error.HTTPError as error:
        return error.code


def expect(status: int, allowed: tuple[int, ...], step: str) -> None:
    if status not in allowed:
        raise GatewayError(f"{step}: LiteLLM {status} döndü")


def ensure(service: ServiceKey, value: str, master_key: str) -> str:
    user: dict[str, object] = {"user_id": service.name, "user_role": service.role}
    # 409: kullanıcı önceki açılışta kurulmuş.
    created = call("POST", "/user/new", master_key, {**user, "auto_create_key": False})
    expect(created, (200, 409), f"{service.name} kullanıcısı")
    if created == 409:
        updated = call("POST", "/user/update", master_key, user)
        expect(updated, (200,), f"{service.name} kullanıcısı")
    settings: dict[str, object] = {
        "key": value,
        "key_alias": service.name,
        "user_id": service.name,
        "allowed_routes": list(service.routes),
    }
    known = call("GET", f"/key/info?key={quote(value, safe='')}", master_key)
    if known == 200:
        updated = call("POST", "/key/update", master_key, settings)
        expect(updated, (200,), f"{service.name} anahtarı")
        return "güncel"
    expect(known, (404,), f"{service.name} anahtarı")
    # Aynı adlı eski anahtar .env'de değiştirilmiş olandır. Yoksa LiteLLM 404 döner.
    deleted = call("POST", "/key/delete", master_key, {"key_aliases": [service.name]})
    expect(deleted, (200, 404), f"{service.name} için eski anahtar")
    generated = call("POST", "/key/generate", master_key, settings)
    expect(generated, (200,), f"{service.name} anahtarı")
    return "yenilendi" if deleted == 200 else "kuruldu"


def schedule_price_list(master_key: str) -> None:
    path = f"/schedule/model_cost_map_reload?hours={PRICE_LIST_HOURS}"
    expect(call("POST", path, master_key), (200,), "fiyat listesinin yenilenmesi")


def check_values(values: list[str]) -> None:
    """Aynı değer iki yerde kullanılırsa dar anahtar da yönetici anahtarı olurdu."""
    if not all(value.startswith("sk-") for value in values):
        raise SystemExit("LiteLLM anahtarları sk- ile başlamalı")
    if len(set(values)) != len(values):
        raise SystemExit("LiteLLM anahtarlarının hepsi birbirinden farklı olmalı")


def main() -> None:
    master_key = os.environ[MASTER_KEY]
    values = [os.environ[service.variable] for service in KEYS]
    check_values([master_key, *values])
    for service, value in zip(KEYS, values, strict=True):
        try:
            result = ensure(service, value, master_key)
        except GatewayError as error:
            raise SystemExit(str(error)) from None
        sys.stdout.write(f"{service.name}: {result}\n")
    try:
        schedule_price_list(master_key)
    except GatewayError as error:
        raise SystemExit(str(error)) from None
    sys.stdout.write(f"fiyat listesi: {PRICE_LIST_HOURS} saatte bir yenilenecek\n")


if __name__ == "__main__":
    main()
