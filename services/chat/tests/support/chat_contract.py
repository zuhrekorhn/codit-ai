"""Uçların cevabı chat sözleşmesindeki şemaya uyuyor mu (contracts/openapi/chat.yaml)?

Görsel ayarları gibi ortak şemalar common.yaml'da duruyor. Doğrulayıcı onları da bulsun diye
common.yaml aynı adla kayıt defterine eklenir.
"""

from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

CONTRACTS = Path(__file__).resolve().parents[4] / "contracts" / "openapi"


def assert_matches(schema: str, body: Any) -> None:
    schemas = yaml.safe_load((CONTRACTS / "chat.yaml").read_text(encoding="utf-8"))
    common = yaml.safe_load((CONTRACTS / "common.yaml").read_text(encoding="utf-8"))
    root = {"$ref": f"#/components/schemas/{schema}", "components": schemas["components"]}
    registry: Registry[Any] = Registry().with_resource(
        "common.yaml", Resource.from_contents(common, default_specification=DRAFT202012)
    )
    checker = Draft202012Validator.FORMAT_CHECKER
    validator = Draft202012Validator(root, format_checker=checker, registry=registry)
    assert list(validator.iter_errors(body)) == []
