"""scripts/keycloak_token.py betiğinin ağa çıkmayan parçalarının testleri."""

import base64
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).parents[2] / "scripts" / "keycloak_token.py"


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("keycloak_token", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


keycloak_token = _load_script()


def _fake_token(claims: dict[str, object]) -> str:
    def part(data: dict[str, object]) -> str:
        raw = base64.urlsafe_b64encode(json.dumps(data).encode()).decode()
        return raw.rstrip("=")

    return f"{part({'alg': 'RS256'})}.{part(claims)}.imza"


def test_env_dosyasindan_istenen_deger_okunur(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "# yorum satırı\n\nPOSTGRES_PASSWORD=abc\nKEYCLOAK_TEST_USER_PASSWORD=a=b=c\n",
        encoding="utf-8",
    )

    assert keycloak_token.read_env_value(env, "KEYCLOAK_TEST_USER_PASSWORD") == "a=b=c"


def test_env_dosyasinda_olmayan_deger_anlasilir_hata_verir(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("POSTGRES_PASSWORD=abc\n", encoding="utf-8")

    with pytest.raises(SystemExit, match="KEYCLOAK_TEST_USER_PASSWORD"):
        keycloak_token.read_env_value(env, "KEYCLOAK_TEST_USER_PASSWORD")


def test_tokenin_icindeki_bilgiler_okunur() -> None:
    token = _fake_token({"uid": "u-1", "wids": ["w-1"], "roles": ["user"]})

    claims = keycloak_token.decode_claims(token)

    assert claims == {"uid": "u-1", "wids": ["w-1"], "roles": ["user"]}
