"""Servisler LiteLLM'e yalnızca kendi dar yetkili anahtarıyla bağlanır (ADR 0010)."""

import importlib.util
import re
from pathlib import Path
from types import ModuleType
from typing import Any, get_args

import pytest
import yaml
from model_service.domain.provider_key import KeyProvider

ROOT = Path(__file__).parents[2]
SCRIPT = ROOT / "infra/litellm/keys.py"
MASTER = "sk-yonetici"
PROVIDER_KEYS = "provider-keys"
VALUE = "sk-dar"
# Yönetici anahtarını yalnızca LiteLLM ve anahtarları kuran adım bilir.
MASTER_KEY_OWNERS = {"litellm", "litellm-keys"}
ADMIN_ROUTES = r"/(key|user|team|config|credentials|model/(new|update|delete))"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("litellm_keys", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


keys = _load()


class FakeGateway:
    """LiteLLM'in anahtar uçları. Cevap kodları 1.114.2'de denendi."""

    def __init__(self) -> None:
        self.users: dict[str, Any] = {}
        self.values: dict[str, dict[str, Any]] = {}
        self.fail_on: str | None = None

    def call(self, method: str, path: str, key: str, body: dict[str, Any] | None = None) -> int:
        assert key == MASTER
        if path == self.fail_on:
            return 500
        if method == "GET":
            return 200 if path.rpartition("=")[2] in self.values else 404
        assert body is not None
        if path == "/user/new":
            exists = body["user_id"] in self.users
            self.users.setdefault(body["user_id"], body["user_role"])
            return 409 if exists else 200
        if path == "/user/update":
            self.users[body["user_id"]] = body["user_role"]
        elif path == "/key/delete":
            old = [v for v, row in self.values.items() if row["key_alias"] in body["key_aliases"]]
            for value in old:
                del self.values[value]
            return 200 if old else 404
        else:
            self.values[body["key"]] = body
        return 200


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch) -> FakeGateway:
    fake = FakeGateway()
    monkeypatch.setattr(keys, "call", fake.call)
    return fake


def _key(name: str) -> Any:
    return next(key for key in keys.KEYS if key.name == name)


def test_anahtar_yalnizca_izinli_uclarla_kurulur(gateway: FakeGateway) -> None:
    assert keys.ensure(_key("media-jobs"), VALUE, MASTER) == "kuruldu"

    assert gateway.values[VALUE]["allowed_routes"] == ["/v1/images/generations"]
    assert gateway.users["media-jobs"] == "internal_user"


def test_ikinci_acilista_izinler_yenilenir(gateway: FakeGateway) -> None:
    keys.ensure(_key("model"), VALUE, MASTER)
    gateway.values[VALUE]["allowed_routes"] = []
    gateway.users["model"] = "proxy_admin"

    assert keys.ensure(_key("model"), VALUE, MASTER) == "güncel"

    assert "/v1/chat/completions" in gateway.values[VALUE]["allowed_routes"]
    assert gateway.users["model"] == keys.VIEWER


def test_env_de_degisen_anahtarin_eskisi_silinir(gateway: FakeGateway) -> None:
    keys.ensure(_key("model"), "sk-eski", MASTER)

    assert keys.ensure(_key("model"), VALUE, MASTER) == "yenilendi"

    assert list(gateway.values) == [VALUE]


def test_beklenmeyen_cevapta_adim_durur_ve_anahtari_yazmaz(gateway: FakeGateway) -> None:
    gateway.fail_on = "/key/generate"

    with pytest.raises(keys.GatewayError) as error:
        keys.ensure(_key("model"), VALUE, MASTER)

    assert VALUE not in str(error.value)
    assert MASTER not in str(error.value)


@pytest.mark.parametrize("values", [[MASTER, MASTER], [MASTER, VALUE, VALUE], [MASTER, "degistir"]])
def test_ayni_ya_da_gecersiz_anahtar_kabul_edilmez(values: list[str]) -> None:
    with pytest.raises(SystemExit):
        keys.check_values(values)


def test_servis_anahtari_yonetim_ucuna_ulasamaz() -> None:
    for service in keys.KEYS:
        if service.name == PROVIDER_KEYS:
            continue
        assert service.routes
        for route in service.routes:
            assert "*" not in route
            assert not re.match(ADMIN_ROUTES, route)


def test_saglayici_anahtarini_yazan_anahtar_yalnizca_anahtar_yuvalarina_ulasir() -> None:
    routes = {"/credentials"} | {
        f"/credentials/{name}{slot}" for name in get_args(KeyProvider) for slot in ("", "-2", "-3")
    }

    assert set(_key(PROVIDER_KEYS).routes) == routes
    assert _key(PROVIDER_KEYS).role == "internal_user"


def test_yonetici_anahtari_servislere_verilmez() -> None:
    services = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))["services"]
    owners = {
        name
        for name, service in services.items()
        if "LITELLM_MASTER_KEY" in str(service.get("environment"))
    }

    assert owners == MASTER_KEY_OWNERS


@pytest.mark.parametrize(
    ("variable", "owners"),
    [
        ("LITELLM_MODEL_KEY", {"model", "model-worker"}),
        ("LITELLM_MEDIA_JOBS_KEY", {"media-jobs"}),
        # Worker panelden istek almaz, sağlayıcı anahtarı yazmasına gerek yok.
        ("LITELLM_PROVIDER_KEYS_KEY", {"model"}),
    ],
)
def test_her_anahtar_yalnizca_kullanan_serviste_durur(variable: str, owners: set[str]) -> None:
    services = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))["services"]
    found = {
        name
        for name, service in services.items()
        if variable in str(service.get("environment")) and name != "litellm-keys"
    }

    assert found == owners


def test_fiyat_listesi_belli_araliklarla_yenilenir(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str, str]] = []

    def call(method: str, path: str, key: str) -> int:
        calls.append((method, path, key))
        return 200 if len(calls) == 1 else 500

    monkeypatch.setattr(keys, "call", call)
    keys.schedule_price_list(MASTER)

    assert calls == [("POST", "/schedule/model_cost_map_reload?hours=6", MASTER)]
    with pytest.raises(keys.GatewayError, match="fiyat listesinin yenilenmesi"):
        keys.schedule_price_list(MASTER)


@pytest.mark.parametrize(
    ("folder", "names"),
    [
        ("services/model/model_service", ["model", PROVIDER_KEYS]),
        ("services/media-jobs/media_jobs_service", ["media-jobs"]),
    ],
)
def test_servisin_litellm_de_cagirdigi_her_uca_izin_var(folder: str, names: list[str]) -> None:
    """Listede olmayan uç 403 döner. Aramalı cevabın ucu unutulmuştu, hiçbir mesaj cevap almadı."""
    code = "".join(
        path.read_text("utf-8") for path in (ROOT / folder / "adapters").glob("litellm*.py")
    )
    used = set(re.findall(r'"(/(?:v1|public|model)/[\w/-]+)[?"]', code))

    assert used
    assert used <= {route for name in names for route in _key(name).routes}
