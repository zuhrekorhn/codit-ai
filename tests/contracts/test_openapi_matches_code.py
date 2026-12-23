"""Servislerin kodu ile contracts/openapi/ aynı şeyi söylüyor mu?

Koddaki her uç sözleşmede aranır. Adres, operationId, başarılı durum kodları, parametreler,
istek ve cevap gövdesinin alanları karşılaştırılır. Sözleşmede olup henüz yazılmamış uçlar hata
sayılmaz. Hata kodları ve alan sınırları (ör. maxLength) karşılaştırılmaz, onları servislerin
kendi testleri dener.

Yeni bir servisin sözleşmesi yazılınca APPS listesine eklenir.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal

import pytest
import yaml
from account_service.config import AccountApiSettings
from account_service.main import create_app as create_account_app
from billing_service.config import BillingApiSettings
from billing_service.main import create_app as create_billing_app
from chat_service.config import ChatApiSettings
from chat_service.main import create_app as create_chat_app
from fastapi import FastAPI, Header
from media_jobs_service.config import MediaJobsApiSettings
from media_jobs_service.main import create_app as create_media_jobs_app
from model_service.config import ModelApiSettings
from model_service.main import create_app as create_model_app
from pydantic import BaseModel
from usage_service.config import UsageApiSettings
from usage_service.main import create_app as create_usage_app

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts" / "openapi"
# Altyapı uçları, sözleşmelerde yer almaz.
NOT_IN_CONTRACT = {"/health", "/ready"}
METHODS = {"get", "post", "put", "patch", "delete"}


def _account_app() -> FastAPI:
    return create_account_app(
        AccountApiSettings.model_validate(
            {
                "ACCOUNT_DATABASE_URL": "postgresql+psycopg://yok@127.0.0.1/yok",
                "KEYCLOAK_URL": "http://127.0.0.1:1",
                "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
                "KEYCLOAK_ACCOUNT_CLIENT_SECRET": "yok",
                "REQUIRED_CONSENTS": "terms:v1,privacy_notice:v1",
                "OPTIONAL_CONSENTS": "marketing:v1",
                # Hiçbir şeyi korumayan, herkesin bildiği anahtarlar.
                "TRIAL_SIGNING_KEYS": "tk1=" + "A" * 42 + "E=",
                "TRIAL_HASH_KEY": "test-" * 8,
                "TURNSTILE_SECRET_KEY": "yok",
            }
        )
    )


def _chat_app() -> FastAPI:
    return create_chat_app(
        ChatApiSettings.model_validate(
            {
                "CHAT_DATABASE_URL": "postgresql+psycopg://yok@127.0.0.1/yok",
                # Hiçbir veriyi korumayan, sıfırlardan oluşan bir anahtar.
                "CHAT_MASTER_KEYS": "mk1=" + "A" * 43 + "=",
                "CHAT_REDIS_URL": "redis://127.0.0.1:1",
                "KEYCLOAK_CHAT_CLIENT_SECRET": "yok",
                "MODEL_URL": "http://127.0.0.1:1",
                "ACCOUNT_URL": "http://127.0.0.1:1",
                "BILLING_URL": "http://127.0.0.1:1",
                "MEDIA_JOBS_URL": "http://127.0.0.1:1",
                "REQUIRED_CONSENTS": "terms:v1,privacy_notice:v1",
                "KEYCLOAK_URL": "http://127.0.0.1:1",
                "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
            }
        )
    )


def _model_app() -> FastAPI:
    return create_model_app(
        ModelApiSettings.model_validate(
            {
                "MODEL_DATABASE_URL": "postgresql+psycopg://yok@127.0.0.1/yok",
                "MODEL_REDIS_URL": "redis://127.0.0.1:1",
                "LITELLM_URL": "http://127.0.0.1:1",
                "LITELLM_MODEL_KEY": "yok",
                "LITELLM_PROVIDER_KEYS_KEY": "yok",
                "KEYCLOAK_URL": "http://127.0.0.1:1",
                "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
            }
        )
    )


def _usage_app() -> FastAPI:
    return create_usage_app(
        UsageApiSettings.model_validate(
            {
                "USAGE_DATABASE_URL": "postgresql+psycopg://yok@127.0.0.1/yok",
                "KEYCLOAK_URL": "http://127.0.0.1:1",
                "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
            }
        )
    )


def _billing_app() -> FastAPI:
    return create_billing_app(
        BillingApiSettings.model_validate(
            {
                "BILLING_DATABASE_URL": "postgresql+psycopg://yok@127.0.0.1/yok",
                "KEYCLOAK_URL": "http://127.0.0.1:1",
                "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
            }
        )
    )


def _media_jobs_app() -> FastAPI:
    return create_media_jobs_app(
        MediaJobsApiSettings.model_validate(
            {
                "MEDIA_JOBS_DATABASE_URL": "postgresql+psycopg://yok@127.0.0.1/yok",
                "KEYCLOAK_URL": "http://127.0.0.1:1",
                "KEYCLOAK_ISSUER": "http://127.0.0.1:1/realms/codit",
                "KEYCLOAK_MEDIA_JOBS_CLIENT_SECRET": "yok",
                "MODEL_URL": "http://127.0.0.1:1",
                "BILLING_URL": "http://127.0.0.1:1",
                "MEDIA_JOBS_STORAGE_ENDPOINT": "http://127.0.0.1:1",
                "MEDIA_JOBS_STORAGE_ACCESS_KEY": "yok",
                "MEDIA_JOBS_STORAGE_SECRET_KEY": "yok",
                "REQUIRED_CONSENTS": "terms:v1",
                "MEDIA_JOBS_MASTER_KEYS": "mk1=" + "A" * 43 + "=",
                "LITELLM_URL": "http://litellm",
                "LITELLM_MEDIA_JOBS_KEY": "sk-yok",
            }
        )
    )


APPS: dict[str, Callable[[], FastAPI]] = {
    "account": _account_app,
    "billing": _billing_app,
    "chat": _chat_app,
    "media-jobs": _media_jobs_app,
    "model": _model_app,
    "usage": _usage_app,
}

# Sözleşmesi yazılmış ama kodu henüz olmayan servisler. Sözleşme koddan önce gelir. Servisin
# paketi açılınca aşağıdaki test kırmızı olur ve servis buradan APPS'e taşınır.
NOT_WRITTEN_YET: dict[str, str] = {}
SERVICES = CONTRACTS.parents[1] / "services"


class Document:
    """Bir OpenAPI belgesi. $ref'leri, başka dosyayı gösterenler dahil, çözer."""

    def __init__(self, content: dict[str, Any]) -> None:
        self.content = content

    def resolve(self, node: dict[str, Any]) -> tuple["Document", dict[str, Any]]:
        if "$ref" not in node:
            return self, node
        file, _, pointer = node["$ref"].partition("#/")
        document = _load(file) if file else self
        target: dict[str, Any] = document.content
        for part in pointer.split("/"):
            target = target[part]
        return document.resolve(target)

    def operations(self) -> dict[tuple[str, str], dict[str, Any]]:
        return {
            (method, path): {**operation, "parameters": self._parameters(item, operation)}
            for path, item in self.content["paths"].items()
            for method, operation in item.items()
            if method in METHODS
        }

    def _parameters(
        self, item: dict[str, Any], operation: dict[str, Any]
    ) -> dict[tuple[str, str], bool]:
        """(yer, ad) ve zorunlu mu. Başlık adında büyük küçük harf fark etmez."""
        found = [
            self.resolve(p)[1]
            for p in [*item.get("parameters", []), *operation.get("parameters", [])]
        ]
        return {(p["in"], p["name"].lower()): p.get("required", False) for p in found}

    def shape(self, schema: dict[str, Any]) -> dict[str, Any]:
        """Şemanın karşılaştırılan kısmı: tür, biçim, enum, alanlar, zorunlu alanlar."""
        document, schema = self.resolve(schema)
        types = schema.get("type", [])
        shape: dict[str, Any] = {
            "types": {types} if isinstance(types, str) else set(types),
            "format": schema.get("format"),
            # Sözleşme boş olabilen enum'a null da yazar, Pydantic yazmaz. Boş olabildiğini zaten
            # türlerdeki null söylüyor.
            "enum": set(schema.get("enum", [schema["const"]] if "const" in schema else []))
            - {None},
            "required": set(schema.get("required", [])),
            "properties": {
                name: document.shape(value) for name, value in schema.get("properties", {}).items()
            },
            "items": document.shape(schema["items"]) if "items" in schema else None,
        }
        for part in (document.shape(p) for p in schema.get("allOf", [])):
            _merge(shape, part)
        for part in (document.shape(p) for p in schema.get("anyOf", schema.get("oneOf", []))):
            _merge(shape, part)
        return shape


def _merge(shape: dict[str, Any], part: dict[str, Any]) -> None:
    for key in ("types", "enum", "required"):
        shape[key] = shape[key] | part[key]
    for name, value in part["properties"].items():
        # oneOf'un dalı ana tanımdaki alanı yalnızca daraltır, tanımı yok olmaz.
        if name in shape["properties"]:
            _merge(shape["properties"][name], value)
        else:
            shape["properties"][name] = value
    shape["format"] = shape["format"] or part["format"]
    shape["items"] = shape["items"] or part["items"]


def _load(name: str) -> Document:
    return Document(yaml.safe_load((CONTRACTS / name).read_text(encoding="utf-8")))


def _shape_differences(code: dict[str, Any], contract: dict[str, Any], where: str) -> list[str]:
    differences = [
        f"{where}: {key} kodda {code[key]}, sözleşmede {contract[key]}"
        for key in ("types", "format", "enum", "required")
        if code[key] != contract[key]
    ]
    names, expected = code["properties"], contract["properties"]
    differences += [f"{where}.{n}: yalnızca birinde var" for n in sorted(names ^ expected.keys())]
    for name in sorted(names.keys() & expected.keys()):
        differences += _shape_differences(names[name], expected[name], f"{where}.{name}")
    if code["items"] and contract["items"]:
        differences += _shape_differences(code["items"], contract["items"], f"{where}[]")
    elif code["items"] != contract["items"]:
        differences.append(f"{where}: liste elemanı yalnızca birinde tanımlı")
    return differences


def _json_shape(document: Document, body: dict[str, Any] | None) -> dict[str, Any]:
    document, body = document.resolve(body or {})
    return document.shape(body.get("content", {}).get("application/json", {}).get("schema", {}))


def _operation_differences(
    code: Document, ours: dict[str, Any], contract: Document, theirs: dict[str, Any], where: str
) -> list[str]:
    differences = []
    if ours["operationId"] != theirs["operationId"]:
        differences.append(
            f"{where}: operationId kodda {ours['operationId']}, sözleşmede {theirs['operationId']}"
        )
    for key in sorted(ours["parameters"].keys() | theirs["parameters"].keys()):
        required, expected = ours["parameters"].get(key), theirs["parameters"].get(key)
        # İsteğe bağlı bir parametreyi kod henüz okumayabilir, çağıran bundan etkilenmez.
        if required != expected and not (required is None and expected is False):
            differences.append(f"{where}: {key} parametresi farklı")
    differences += _shape_differences(
        _json_shape(code, ours.get("requestBody")),
        _json_shape(contract, theirs.get("requestBody")),
        f"{where} istek",
    )
    in_code, in_contract = (
        {status for status in operation["responses"] if status.startswith("2")}
        for operation in (ours, theirs)
    )
    differences += [f"{where}: {s} yalnızca birinde var" for s in sorted(in_code ^ in_contract)]
    for status in sorted(in_code & in_contract):
        differences += _shape_differences(
            _json_shape(code, ours["responses"][status]),
            _json_shape(contract, theirs["responses"][status]),
            f"{where} {status}",
        )
    return differences


def differences(app: FastAPI, contract: Document) -> list[str]:
    code = Document(app.openapi())
    written = contract.operations()
    found = []
    for (method, path), ours in code.operations().items():
        if path in NOT_IN_CONTRACT:
            continue
        where = f"{method.upper()} {path}"
        theirs = written.get((method, path))
        if theirs is None:
            found.append(f"{where}: sözleşmede yok")
        else:
            found += _operation_differences(code, ours, contract, theirs, where)
    return found


@pytest.mark.parametrize("service", APPS)
def test_kod_sozlesmeye_uyar(service: str) -> None:
    assert differences(APPS[service](), _load(f"{service}.yaml")) == []


def test_her_sozlesme_denetleniyor() -> None:
    contracts = {p.stem for p in CONTRACTS.glob("*.yaml")} - {"common"}
    assert contracts == APPS.keys() | NOT_WRITTEN_YET.keys()


@pytest.mark.parametrize(("service", "package"), NOT_WRITTEN_YET.items())
def test_kodu_yazilan_servis_denetlenir(service: str, package: str) -> None:
    assert not (SERVICES / service / package).exists(), f"{service} artık APPS'e taşınmalı"


# Karşılaştırmanın kendisi: her fark türü gerçekten yakalanıyor mu?


class Pet(BaseModel):
    name: str
    kind: Literal["cat", "dog"]


def _pet_app(
    path: str = "/v1/pets", model: type[BaseModel] = Pet, status: int = 200, operation: str = "pet"
) -> FastAPI:
    app = FastAPI()

    @app.post(path, operation_id=operation, status_code=status, response_model=model)
    async def endpoint(body: Pet, x_key: Annotated[str, Header()]) -> None: ...

    return app


class PetWithExtra(Pet):
    age: int


class PetWithOptionalName(Pet):
    name: str = ""


class PetWithFreeKind(BaseModel):
    name: str
    kind: str


def test_ayni_olan_icin_fark_bulunmaz() -> None:
    assert differences(_pet_app(), Document(_pet_app().openapi())) == []


@pytest.mark.parametrize(
    ("app", "expected"),
    [
        (_pet_app(path="/v1/cats"), "sözleşmede yok"),
        (_pet_app(operation="other"), "operationId"),
        (_pet_app(status=201), "201 yalnızca birinde var"),
        (_pet_app(model=PetWithExtra), "200.age"),
        (_pet_app(model=PetWithOptionalName), "required"),
        (_pet_app(model=PetWithFreeKind), "enum"),
    ],
    ids=["adres", "operationId", "durum", "fazla alan", "zorunluluk", "enum"],
)
def test_fark_yakalanir(app: FastAPI, expected: str) -> None:
    found = differences(app, Document(_pet_app().openapi()))

    assert any(expected in item for item in found), found


def test_zorunlu_parametre_farki_yakalanir() -> None:
    contract = _pet_app().openapi()
    contract["paths"]["/v1/pets"]["post"]["parameters"] = []

    assert any("x-key" in item for item in differences(_pet_app(), Document(contract)))


def test_oneof_dalinin_daralttigi_alan_ana_tanimini_korur() -> None:
    number = {"type": ["integer", "null"], "format": "int64"}
    schema = {
        "properties": {"tokens": number},
        "oneOf": [
            {"properties": {"tokens": {"type": "integer"}}},
            {"properties": {"tokens": {"type": "null"}}},
        ],
    }

    shape = Document({}).shape(schema)["properties"]["tokens"]

    assert (shape["types"], shape["format"]) == ({"integer", "null"}, "int64")
